"""OpenStreetMap source: osm2rdf extract of the LyonTech-la Doua campus (scripts/data/osm.ttl).

Dataset: https://w3id.org/piirrite/data/dataset/osm (triples in the graph …/graph/environment)

Entities:
  - a tagged OSM element (node, way or relation) gives at most one entity, with an opaque IRI
    `https://w3id.org/piirrite/data/environment/<uuid>` (`base.entity_iri`: the IRI does not reflect the source);
    its parts have derived IRIs, `<entity>/geometry` and `<entity>/value/<Property>[/<n>]` (no blank node);
  - the class depends first on the geometry type: point → PointOfInterest, polygon → AreaOfInterest, line →
    NavigablePath if it is walkable (`is_navigable_line`: path or platform tag, minor road, major road with a
    sidewalk; never `foot=no`), PolylineOfInterest otherwise. A closed way that osm2rdf rendered as a polygon but
    that is linear according to OSM conventions (`highway`, `barrier`, `area=no`) becomes a line again. Untagged
    ways (rings of multipolygons) and relations without an area (associated streets, stops, sites: GEOMETRYCOLLECTION
    geometry) give no entity;
  - a multipolygon (relation with several polygons) is split into independent areas, one per polygon, which all
    take over its tags, its label and its provenance (the TBox wants one `sf:Polygon` per area; OSM is only one
    source among others). IRI: `entity_iri("<element>#<rank>")`, rank of the polygon in the WKT of osm2rdf (stable,
    the dump is frozen);
  - label (`rdfs:label`): the OSM name, otherwise a label composed in French and in English (entity kind, reference,
    level);
  - provenance: the OSM element (`dcterms:source`), its version (`owl:versionInfo`) and its date (`dcterms:modified`);
  - containment: `geo:sfContains` from an area to the entities it contains, taken from the computations of osm2rdf
    (containment in plan, regardless of the level); for a split multipolygon, containment goes to the polygon that
    contains the entity (shapely); a containment that the geometry contradicts (entity more than 1 m away from the
    area) is dropped.
Navigation graph (module `navigation`): navigable paths are replaced by their segments and completed with derived
connections; `geo:sfTouches` between neighbouring edges; `geo:sfIntersects` from an edge to each area it crosses (on a
compatible level); `passesBy` to the points of interest less than 5 m away, on the same level and on the same side of
a wall (indoors or outdoors; entrances count for both sides). Tag reading is in `osm_tags`.
"""
from __future__ import annotations

import csv
import io
import json
from collections import Counter
from functools import lru_cache
from dataclasses import dataclass
from pathlib import Path

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, OWL, PROV, RDF, RDFS, SKOS, XSD
from shapely import wkt as shapely_wkt
from shapely.geometry import LineString, Point
from shapely.geometry import shape as geojson_shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import transform
from shapely.strtree import STRtree

from utilities.utilities import display_progress_bar

from .base import ODBL, BuildContext, FileSource, entity_iri, geo, init_graph, osm, piirrite, sf
from .context import Field, fields
from .navigation import Edge, Network, build_network, declared_levels, is_indoor, levels_or_ground, projection
from .osm_tags import UNKNOWN, TagTranslator, Translated, Value

#: (non-standard) namespace of the topological relations computed by osm2rdf
OSM2RDF_SF = Namespace('http://www.opengis.net/rdf#')
#: maximum distance between an edge and a point of interest it passes by (passesBy), in metres
PASSES_BY_DISTANCE = 5.0


class OsmSource(FileSource):
    id = 'osm'
    file = 'scripts/data/osm.ttl'
    media_type = 'text/turtle'
    title = {'fr': 'OpenStreetMap : campus LyonTech-la Doua',
             'en': 'OpenStreetMap: LyonTech-la Doua campus'}
    description = {'fr': 'Extrait OpenStreetMap des éléments qui touchent le contour du campus (way 394434727), '
                         'converti en RDF par osm2rdf et traduit dans le modèle PIIRRITE.',
                   'en': 'OpenStreetMap extract of the elements that touch the campus outline (way 394434727), '
                         'converted to RDF by osm2rdf and translated into the PIIRRITE model.'}
    license = ODBL
    rights_holder = '© OpenStreetMap contributors'
    #: outline of the extracted area (extraction_osm/README.md), relative to the modelet directory
    outline_file = 'scripts/data/osm/campus-outline.geojson'

    def read(self, path: Path) -> Graph:
        print('Reading the OSM data…')
        osm_graph = Graph()
        osm_graph.parse(path, format='turtle')
        print('OSM data read.')
        return osm_graph

    def build(self, raw: Graph, context: BuildContext) -> Graph:
        data_graph = init_graph()
        translator = TagTranslator(context.vocabulary)
        outline = load_outline(context.modelet_dir / self.outline_file)
        entity_report, to_fix = use_osm_data_to_fill_in_data_graph(raw, translator, context.vocabulary, data_graph,
                                                                   outline)
        reports = context.modelet_dir / 'ABox' / 'reports'
        reports.mkdir(parents=True, exist_ok=True)
        (reports / 'osm-tags.txt').write_text(''.join(line + '\n' for line in translator.report()), encoding='utf-8')
        (reports / 'osm-entities.txt').write_text(''.join(line + '\n' for line in entity_report), encoding='utf-8')
        (reports / 'osm-to-fix.csv').write_text(to_fix, encoding='utf-8')
        print(translator.report()[0])
        print('\n'.join(entity_report))
        return data_graph

    def extra_metadata(self, raw: Graph, g: Graph) -> None:
        # Date of the latest OSM edit in the extract: lower bound of its freshness
        stamps = [str(o) for o in raw.objects(None, osm['meta/timestamp'])]
        if stamps:
            g.add((self.dataset, DCTERMS.modified, Literal(utc(max(stamps)), datatype=XSD.dateTime)))


###########################
# Classification
###########################

#: tags that make a line a navigable path (original list, written as key=value)
PATH_TAGS = {
    # Pedestrians
    'highway=footway', 'highway=pedestrian', 'highway=steps', 'highway=path', 'footway=sidewalk',
    'footway=crossing', 'footway=yes', 'sidewalk=both', 'sidewalk=left', 'sidewalk=right', 'sidewalk=yes',
    'foot=yes', 'foot=designated', 'foot=permissive',
    # Pedestrians - indoors
    'highway=corridor', 'indoor=corridor', 'highway=elevator', 'elevator=yes', 'conveying=forward',
    'conveying=backward', 'conveying=reversible', 'escalator=yes',
    # Bicycles
    'highway=cycleway', 'bicycle=yes', 'bicycle=designated', 'bicycle=permissive', 'cycleway=lane',
    'cycleway=track', 'cycleway=both', 'cycleway=left', 'cycleway=right', 'cycleway=shared', 'cycleway=opposite',
    'cycleway=opposite_lane', 'cycleway=opposite_track',
    # Skateboards
    'skating=yes',
    # Wheelchairs
    'wheelchair=yes', 'wheelchair=designated', 'wheelchair=limited', 'kerb=lowered', 'kerb=flush',
    'ramp:wheelchair=yes', 'tactile_paving=yes',
    # Public transport platforms
    'public_transport=platform', 'railway=platform', 'highway=platform',
}

#: roads where people walk on the carriageway for lack of a separate sidewalk: walkable unless `foot=no` or
#: `foot=use_sidepath`. They keep their `Highway` value, which conditions can target ("avoid the carriageway").
WALKABLE_ROADS = {'service', 'residential', 'unclassified', 'living_street', 'track', 'tertiary', 'tertiary_link'}
#: major roads: walkable only with a sidewalk declared on the way, or explicit pedestrian access
MAJOR_ROADS = {'primary', 'primary_link', 'secondary', 'secondary_link', 'trunk', 'trunk_link', 'motorway',
               'motorway_link'}
SIDEWALK_KEYS = ('sidewalk', 'sidewalk:both', 'sidewalk:left', 'sidewalk:right')
SIDEWALK_PRESENT = {'both', 'left', 'right', 'yes'}
FOOT_ALLOWED = {'yes', 'designated', 'permissive'}
#: walking on the way itself is not allowed; `use_sidepath`: pedestrians must use the separately mapped sidewalk
FOOT_FORBIDDEN = {'no', 'use_sidepath'}


def is_navigable_line(tags: dict[str, str]) -> bool:
    """Is an OSM line a walkable path? `foot=no` always wins; a major road is walkable only with a sidewalk declared
    on the way (`sidewalk=separate` does not count: the sidewalk is then a separate path) or explicit pedestrian
    access; a minor road always is; otherwise, a path tag is needed (`PATH_TAGS`)."""
    if tags.get('foot') in FOOT_FORBIDDEN:
        return False
    highway = tags.get('highway')
    if highway in MAJOR_ROADS:
        return tags.get('foot') in FOOT_ALLOWED or any(tags.get(k) in SIDEWALK_PRESENT for k in SIDEWALK_KEYS)
    if highway in WALKABLE_ROADS:
        return True
    return any(f'{k}={v}' in PATH_TAGS for k, v in tags.items())
#: on a closed way, these keys make an area (building, room, park…) even with `highway` or `barrier`
AREA_KEYS = ('building', 'building:part', 'amenity', 'leisure', 'landuse', 'natural', 'indoor', 'room', 'shop',
             'man_made', 'parking', 'place')
#: tags that describe the structure of an OSM relation, not the entity
RELATION_STRUCTURE_KEYS = {'type'}
#: order of preference of the keys when choosing the entity kind that names an unnamed entity
KIND_KEY_PRIORITY = ('amenity', 'shop', 'office', 'healthcare', 'tourism', 'leisure', 'sport', 'emergency',
                     'public_transport', 'railway', 'highway', 'entrance', 'door', 'room', 'indoor', 'building',
                     'building:part', 'man_made', 'barrier', 'landuse', 'natural', 'place')
CLASS_LABELS = {
    piirrite.PointOfInterest: ("point d'intérêt", 'point of interest'),
    piirrite.PolylineOfInterest: ("polyligne d'intérêt", 'polyline of interest'),
    piirrite.NavigablePath: ('chemin navigable', 'navigable path'),
    piirrite.AreaOfInterest: ("zone d'intérêt", 'area of interest'),
}
#: French and English labels of the derived connection kinds and of the sides of an entrance (`navigation`)
LINK_KINDS = {'entrance': ('entrée', 'entrance'), 'elevator': ('ascenseur', 'elevator'),
              'stairs': ("cage d'escalier", 'stairwell')}
LINK_SIDES = {'indoor': ('intérieur', 'indoor'), 'outdoor': ('extérieur', 'outdoor')}
SF_TYPES = {'POINT': sf.Point, 'LINESTRING': sf.LineString, 'POLYGON': sf.Polygon, 'MULTIPOLYGON': sf.MultiPolygon}


@dataclass
class Entity:
    iri: URIRef
    cls: URIRef
    wkt: str
    tags: list[tuple[str, str]]
    element: URIRef                      # the original OSM element


def shape_of(geometry_as_wkt: str) -> str:
    return geometry_as_wkt.split('(', 1)[0].strip().upper()


def closed_way_is_linear(tags: dict[str, str]) -> bool:
    """Is a closed way a loop (line) rather than an area, according to OSM conventions?"""
    if tags.get('area') in ('yes', 'no'):
        return tags['area'] == 'no'
    if any(k in tags for k in AREA_KEYS):
        return False
    return ('highway' in tags and tags['highway'] != 'elevator') or 'barrier' in tags


def polygon_parts(geometry_as_wkt: str) -> list[str]:
    """`MULTIPOLYGON(((…)),((…),(…)))` → one `POLYGON((…))` per polygon (with its holes), coordinates copied."""
    inner = geometry_as_wkt.strip()[len('MULTIPOLYGON'):].strip()[1:-1]
    parts, depth, start = [], 0, 0
    for i, c in enumerate(inner):
        if c == '(':
            if depth == 0:
                start = i
            depth += 1
        elif c == ')':
            depth -= 1
            if depth == 0:
                parts.append(f'POLYGON{inner[start:i + 1]}')
    return parts


@lru_cache(maxsize=None)
def geometry(geometry_as_wkt: str):
    return shapely_wkt.loads(geometry_as_wkt)


@lru_cache(maxsize=None)
def metric(geometry_as_wkt: str):
    """The geometry in Lambert-93 (metres), for tolerances."""
    return transform(projection, geometry(geometry_as_wkt))


#: beyond this distance, a containment computed by osm2rdf is contradicted by the geometry and dropped
CONTAINMENT_TOLERANCE_M = 1.0


def containing_parts(b: 'Entity', parts: list['Entity']) -> list['Entity']:
    """The polygons of a split multipolygon that contain `b` (osm2rdf computed containment on the whole): those that
    cover it, otherwise the one that covers the largest part of it."""
    if len(parts) == 1:
        return parts
    inside = geometry(b.wkt)
    covering = [a for a in parts if geometry(a.wkt).covers(inside)]
    if covering:
        return covering
    overlaps = [(geometry(a.wkt).intersection(inside), a) for a in parts]
    measured = [(x.area or x.length or 1.0, a) for x, a in overlaps if not x.is_empty]
    return [max(measured, key=lambda m: m[0])[1]] if measured else []


def ring_as_linestring(geometry_as_wkt: str) -> str | None:
    """`POLYGON((x y, …))` with a single ring → `LINESTRING(x y, …)`, coordinates copied as they are."""
    inner = geometry_as_wkt.strip()[len('POLYGON'):].strip()
    if inner.startswith('((') and inner.endswith('))') and '),' not in inner.replace(' ', ''):
        return f'LINESTRING({inner[2:-2]})'
    return None


def classify(osm_type: str, shape: str, tags: dict[str, str]) -> URIRef | None:
    if shape == 'POINT':
        return piirrite.PointOfInterest if osm_type == 'node' else None
    if shape in ('POLYGON', 'MULTIPOLYGON'):
        return piirrite.AreaOfInterest
    if shape == 'LINESTRING':
        return piirrite.NavigablePath if is_navigable_line(tags) else piirrite.PolylineOfInterest
    return None


def get_geometry(FoI_OSM_URI: URIRef, osm_graph: Graph) -> str | None:
    """The WKT geometry of the element, if it has exactly one."""
    found = [str(w) for g in osm_graph.objects(FoI_OSM_URI, geo.hasGeometry) for w in osm_graph.objects(g, geo.asWKT)]
    return found[0] if len(found) == 1 else None


def get_properties(FoI_OSM_URI: URIRef, osm_graph: Graph) -> list[tuple[str, str]]:
    properties = list()
    for p, o in osm_graph.predicate_objects(FoI_OSM_URI):
        if isinstance(p, URIRef) and str(p).startswith(str(osm)) and 'wiki/Key:' in str(p):
            properties.append((str(p).split('wiki/Key:', 1)[1], str(o)))
    return properties


def load_outline(path: Path) -> BaseGeometry | None:
    """The outline of the extracted area (GeoJSON written by extraction_osm/extract.sh), or None if absent."""
    if not path.exists():
        return None
    features = json.loads(path.read_text(encoding='utf-8'))['features']
    return geojson_shape(features[0]['geometry'])


def touches_outline(osm_type: str, geometry_as_wkt: str, outline: BaseGeometry | None) -> bool:
    """Is the element in the area? osmium's `smart` strategy also brings in ways and relations that do not touch
    the outline (pulled in through relations): they are dropped. Nodes are always kept: they belong to ways that
    touch the outline and are kept whole."""
    return outline is None or osm_type == 'node' or shapely_wkt.loads(geometry_as_wkt).intersects(outline)


def make_entities(element: URIRef, osm_type: str, osm_graph: Graph, stats: Counter,
                  outline: BaseGeometry | None = None) -> list[Entity]:
    """The entities drawn from an OSM element: none, one, or one per polygon of a multipolygon."""
    tags = get_properties(element, osm_graph)
    if osm_type == 'relation':
        tags = [(k, v) for k, v in tags if k not in RELATION_STRUCTURE_KEYS]
    if not tags:
        stats[f'{osm_type} without tags: ignored'] += 1
        return []
    geometry_as_wkt = get_geometry(element, osm_graph)
    if geometry_as_wkt is None:
        stats[f'{osm_type} without a single geometry: ignored'] += 1
        return []
    if not touches_outline(osm_type, geometry_as_wkt, outline):
        stats[f'{osm_type} outside the outline: ignored'] += 1
        return []
    tag_dict = dict(tags)
    shape = shape_of(geometry_as_wkt)
    if osm_type == 'way' and shape == 'POLYGON' and closed_way_is_linear(tag_dict):
        line = ring_as_linestring(geometry_as_wkt)
        if line:
            geometry_as_wkt, shape = line, 'LINESTRING'
            stats['linear closed way: polygon turned into a line'] += 1
    cls = classify(osm_type, shape, tag_dict)
    if cls is None:
        stats[f'{osm_type} with {shape} geometry: ignored'] += 1
        return []
    stats[f'{osm_type} → {str(cls).split("#")[1]}'] += 1
    if shape == 'MULTIPOLYGON':
        parts = polygon_parts(geometry_as_wkt)
        if len(parts) > 1:
            stats[f'{osm_type} multipolygon split into independent areas'] += 1
            stats['areas from split multipolygons'] += len(parts)
            return [Entity(entity_iri(f'{element}#{n}'), cls, part, tags, element) for n, part in enumerate(parts, 1)]
        geometry_as_wkt = parts[0]
        stats[f'{osm_type} single-polygon multipolygon: turned into a polygon'] += 1
    return [Entity(entity_iri(str(element)), cls, geometry_as_wkt, tags, element)]


###########################
# Labels, provenance, writing
###########################

def first_kind(tags: dict[str, str], translator: TagTranslator) -> URIRef | None:
    order = {k: i for i, k in enumerate(KIND_KEY_PRIORITY)}
    for key in sorted(tags, key=lambda k: (order.get(k, len(order)), k)):
        for part in [tags[key].strip(), *(x.strip() for x in tags[key].split(';'))]:
            kind = translator.kinds.get(f'{key}={part}')
            if kind is not None:
                return kind
    return None


def labels(tags: dict[str, str], cls: URIRef, translator: TagTranslator, vocabulary: Graph) -> list[Literal]:
    name = tags.get('name', '').strip()
    if name not in UNKNOWN:
        return [Literal(name)] + [Literal(tags[f'name:{lang}'].strip(), lang=lang) for lang in ('fr', 'en')
                                  if tags.get(f'name:{lang}', '').strip() not in UNKNOWN]
    kind = first_kind(tags, translator)
    out = []
    for i, lang in enumerate(('fr', 'en')):
        head = next((str(l) for l in vocabulary.objects(kind, SKOS.prefLabel) if l.language == lang), None) \
            if kind is not None else None
        text = head or CLASS_LABELS[cls][i]
        text = text[:1].upper() + text[1:]
        ref = tags.get('ref', '').strip()
        if ref not in UNKNOWN:
            text += f' {ref}'
        level = [x.strip() for x in tags.get('level', '').split(';') if x.strip() not in UNKNOWN]
        if level:
            word = ('niveau', 'niveaux', 'level', 'levels')[2 * i + (len(level) > 1)]
            text += f', {word} {", ".join(level)}'
        out.append(Literal(text, lang=lang))
    return out


def link_labels(edge: Edge, source_labels: list[Literal]) -> list[Literal]:
    """Labels such as "Liaison déduite (entrée, intérieur) : Bâtiment Ada Byron"@fr and
    "Derived connection (entrance, indoor): Ada Byron building"@en."""
    plain = next((str(l) for l in source_labels if not l.language), None)
    by_lang = {l.language: str(l) for l in source_labels if l.language}
    kind_fr, kind_en = LINK_KINDS[edge.kind]
    detail_fr, detail_en = LINK_SIDES.get(edge.detail, (edge.detail, edge.detail))
    return [Literal(f'Liaison déduite ({kind_fr}, {detail_fr}) : {by_lang.get("fr", plain)}', lang='fr'),
            Literal(f'Derived connection ({kind_en}, {detail_en}): {by_lang.get("en", plain)}', lang='en')]


def utc(stamp: str) -> str:
    """OSM dates are in UTC; osm2rdf leaves out the time zone."""
    return stamp if stamp.endswith('Z') or '+' in stamp[10:] else stamp + 'Z'


def write_entity(g: Graph, iri: URIRef, cls: URIRef, geometry_as_wkt: str, translated: Translated,
                 translator: TagTranslator, label_list: list[Literal]) -> None:
    g.add((iri, RDF.type, cls))
    geometry = URIRef(f'{iri}/geometry')
    g.add((iri, geo.hasGeometry, geometry))
    g.add((geometry, RDF.type, SF_TYPES[shape_of(geometry_as_wkt)]))
    g.add((geometry, geo.asWKT, Literal(geometry_as_wkt, datatype=geo.wktLiteral)))
    translator.write(iri, translated, g)
    for label in label_list:
        g.add((iri, RDFS.label, label))


def write_provenance(g: Graph, iri: URIRef, element: URIRef, osm_graph: Graph) -> None:
    g.add((iri, DCTERMS.source, element))
    version = next(osm_graph.objects(element, osm['meta/version']), None)
    if version is not None:
        g.add((iri, OWL.versionInfo, Literal(str(version))))
    stamps = sorted({str(o) for o in osm_graph.objects(element, osm['meta/timestamp'])})
    if stamps:
        g.add((iri, DCTERMS.modified, Literal(utc(stamps[-1]), datatype=XSD.dateTime)))


###########################
# Navigation graph: writing and context
###########################

def with_lengths(translated: Translated, ed: Edge, spec: dict[str, Field]) -> Translated:
    """The values of an edge, completed with its length and its equivalent length (`spec`: their records)."""
    pair = zip((spec['length'], spec['equivalent_length']), ed.lengths.rounded())
    return Translated(translated.kinds, translated.values + [(f.prop, Value(Literal(x), f.unit)) for f, x in pair])


def write_network(network: Network, osm_graph: Graph, translator: TagTranslator, vocabulary: Graph,
                  label_of: dict[URIRef, list[Literal]], g: Graph) -> None:
    translated: dict[URIRef, Translated] = {}
    spec = fields('navigation')
    n = len(network.edges)
    for count, ed in enumerate(network.edges):
        if ed.kind == 'segment':
            # a single translation (counted in the report) per OSM way, copied onto each of its segments
            if ed.source.iri not in translated:
                translated[ed.source.iri] = translator.translate(ed.tags)
            write_entity(g, ed.iri, piirrite.NavigablePath, ed.wkt, with_lengths(translated[ed.source.iri], ed, spec),
                         translator, label_of[ed.source.iri])
            write_provenance(g, ed.iri, ed.source.element, osm_graph)
        else:
            write_entity(g, ed.iri, piirrite.NavigablePath, ed.wkt,
                         with_lengths(translator.translate(ed.tags, count=False), ed, spec), translator, link_labels(ed, label_of[ed.source.iri]))
            g.add((ed.iri, PROV.wasDerivedFrom, ed.source.iri))
        for other in ed.touches:
            g.add((ed.iri, geo.sfTouches, other))
        display_progress_bar(count, n, message=f'of the {n} edges written…')
    print()


def edge_shape(ed: Edge):
    pts = [tuple(map(float, c.split())) for c in ed.coords]
    return Point(pts[0]) if len(set(pts)) == 1 else LineString(pts)


def add_context_links(network: Network, areas: list[Entity], g: Graph, stats: Counter) -> None:
    """geo:sfIntersects from an edge to each area whose interior it crosses, on a compatible level (an area without
    a declared level, such as a building, applies to every level)."""
    shapes = [shapely_wkt.loads(a.wkt) for a in areas]
    area_levels = [declared_levels(dict(a.tags)) for a in areas]
    tree = STRtree(shapes)
    for ed in network.edges:
        line = edge_shape(ed)
        for k in tree.query(line, predicate='intersects'):
            if area_levels[k] and not (area_levels[k] & ed.levels):
                continue
            if line.relate_pattern(shapes[k], 'T********'):
                g.add((ed.iri, geo.sfIntersects, areas[k].iri))
                stats['edge → crossed area (geo:sfIntersects)'] += 1


def edge_side(ed: Edge) -> bool | None:
    """True indoors, False outdoors, None on both sides. An entrance connection crosses the wall; an elevator or
    stairs connection is always indoors."""
    if ed.kind == 'entrance':
        return None
    return ed.kind in ('elevator', 'stairs') or is_indoor(dict(ed.tags))


def point_sides(points: list[Entity], areas: list[Entity]) -> list[bool | None]:
    """Side of each point: None for an entrance or a door (it is in the wall), True for a point tagged `indoor` or
    lying within the footprint of a building, False otherwise (a bench against the façade is outdoors)."""
    footprints = [shapely_wkt.loads(a.wkt) for a in areas if 'building' in dict(a.tags)]
    tree = STRtree(footprints)
    sides: list[bool | None] = []
    for p in points:
        tags = dict(p.tags)
        if 'entrance' in tags or 'door' in tags:
            sides.append(None)
        elif is_indoor(tags):
            sides.append(True)
        else:
            sides.append(len(tree.query(shapely_wkt.loads(p.wkt), predicate='within')) > 0)
    return sides


def add_passes_by(network: Network, points: list[Entity], areas: list[Entity], g: Graph, stats: Counter) -> None:
    """passesBy from an edge to each point of interest less than PASSES_BY_DISTANCE metres away, on the same level and
    on the same side of a wall (indoors or outdoors, see `edge_side` and `point_sides`): a corridor does not pass by a
    bench standing outdoors against the façade."""
    pts = [transform(projection, shapely_wkt.loads(p.wkt)) for p in points]
    pt_levels = [levels_or_ground(dict(p.tags)) for p in points]
    pt_sides = point_sides(points, areas)
    tree = STRtree(pts)
    for ed in network.edges:
        line = transform(projection, edge_shape(ed))
        side = edge_side(ed)
        for k in tree.query(line.buffer(PASSES_BY_DISTANCE)):
            if pt_levels[k] & ed.levels and line.distance(pts[k]) < PASSES_BY_DISTANCE:
                if side is not None and pt_sides[k] is not None and side != pt_sides[k]:
                    stats['passesBy dropped: point and edge on either side of a wall'] += 1
                    continue
                g.add((ed.iri, piirrite.passesBy, points[k].iri))
                stats['passesBy'] += 1


def fix_list(network: Network, label_of: dict[URIRef, list[Literal]]) -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator='\n')
    w.writerow(['osm_element', 'problem', 'label'])
    for e, problem in sorted(network.to_fix, key=lambda x: (x[1], str(x[0].element))):
        w.writerow([str(e.element), problem, str(label_of[e.iri][0])])
    return out.getvalue()


###########################
# Translation
###########################

def use_osm_data_to_fill_in_data_graph(
        osm_graph: Graph,
        translator: TagTranslator,
        vocabulary: Graph,
        data_graph: Graph,
        outline: BaseGeometry | None = None
) -> tuple[list[str], str]:
    """Fills `data_graph`; returns the report on entities and the CSV list of the elements to fix in OSM."""
    stats: Counter = Counter()
    parts_of: dict[URIRef, list[Entity]] = {}       # OSM element → its entities (several: split multipolygon)

    # Pass 1: nodes, ways, relations
    for osm_type in ('node', 'way', 'relation'):
        elements = sorted(s for s in set(osm_graph.subjects(RDF.type, osm[osm_type])) if isinstance(s, URIRef))
        n = len(elements)
        for count, element in enumerate(elements):
            found = make_entities(element, osm_type, osm_graph, stats, outline)
            if found:
                parts_of[element] = found
            display_progress_bar(count, n, message=f'of the {n} OSM {osm_type}s read…')
        print()

    entities = [e for found in parts_of.values() for e in found]
    by_class = {c: [e for e in entities if e.cls == c] for c in CLASS_LABELS}
    points, paths, areas = by_class[piirrite.PointOfInterest], by_class[piirrite.NavigablePath], \
        by_class[piirrite.AreaOfInterest]
    label_of = {e.iri: labels(dict(e.tags), e.cls, translator, vocabulary) for e in entities}

    # Pass 2: entities other than navigable paths (those are replaced by their segments)
    for e in entities:
        if e.cls != piirrite.NavigablePath:
            write_entity(data_graph, e.iri, e.cls, e.wkt, translator.translate(e.tags), translator, label_of[e.iri])
            write_provenance(data_graph, e.iri, e.element, osm_graph)

    # Pass 3: navigation graph
    print('Building the navigation graph…')
    network = build_network(paths, points, areas)
    write_network(network, osm_graph, translator, vocabulary, label_of, data_graph)

    # Pass 4: containments computed by osm2rdf (a navigable way is replaced by its segments)
    for s, o in osm_graph.subject_objects(OSM2RDF_SF.sfContains):
        containers, contained = parts_of.get(s), parts_of.get(o)
        if not containers or not contained or s == o or containers[0].cls != piirrite.AreaOfInterest:
            continue
        for b in contained:
            targets = [ed.iri for ed in network.segments_of[b.iri]] if b.cls == piirrite.NavigablePath else [b.iri]
            for a in containing_parts(b, containers):
                # OSM is only a source: a containment that the geometry contradicts (more than 1 m) is dropped
                if metric(a.wkt).distance(metric(b.wkt)) > CONTAINMENT_TOLERANCE_M:
                    stats['osm2rdf containments contradicted by the geometry: dropped'] += 1
                    continue
                for t in targets:
                    data_graph.add((a.iri, geo.sfContains, t))
                    stats['containments (geo:sfContains)'] += 1

    # Pass 5: context and points of interest passed by, per edge and per level
    print('Crossed areas and points of interest passed by…')
    add_context_links(network, areas, data_graph, stats)
    add_passes_by(network, points, areas, data_graph, stats)

    named = sum(1 for e in entities if dict(e.tags).get('name', '').strip() not in UNKNOWN)
    lines = [f'OSM entities: {len(entities)} ({named} named in OSM, {len(entities) - named} with a composed label)']
    lines += [f'{k}: {n}' for k, n in sorted(stats.items())]
    lines += ['', 'Navigation graph:'] + [f'{k}: {n}' for k, n in sorted(network.stats.items())]
    lines += [f'elements to fix in OSM: {len(network.to_fix)} (ABox/reports/osm-to-fix.csv)']
    return lines, fix_list(network, label_of)
