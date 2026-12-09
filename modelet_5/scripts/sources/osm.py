"""Source OpenStreetMap : extrait osm2rdf du campus LyonTech-la Doua (scripts/data/osm.ttl).

Jeu de données : https://w3id.org/piirrite/data/dataset/osm (triplets dans le graphe …/graph/environment)

Entités (sous-étape 2.5) :
  - un élément OSM étiqueté (node, way ou relation) donne au plus une entité, d'IRI opaque
    `https://w3id.org/piirrite/data/environment/<uuid>` (`base.entity_iri` : l'IRI ne reflète pas la source) ;
    ses parties ont des IRI dérivés, `<entité>/geometry` et `<entité>/value/<Propriété>[/<n>]` (aucun nœud blanc,
    D4) ;
  - la classe dépend d'abord du type de géométrie : point → PointOfInterest, polygone → AreaOfInterest, ligne →
    NavigablePath si elle est praticable à pied (`is_navigable_line` : étiquette de cheminement ou de quai, petite
    voie, grande voie avec trottoir ; jamais `foot=no`), PolylineOfInterest sinon. Une way fermée qu'osm2rdf a
    rendue en polygone mais qui est linéaire d'après les conventions OSM (`highway`, `barrier`, `area=no`) redevient
    une ligne. Les ways sans étiquette (anneaux des multipolygones) et les relations sans surface (rues associées,
    arrêts, sites : géométrie GEOMETRYCOLLECTION) ne donnent pas d'entité ;
  - un multipolygone (relation à plusieurs polygones) est découpé en zones indépendantes, une par polygone, qui
    reprennent toutes ses étiquettes, son libellé et sa provenance (décision du 2026-11-12 : la TBox veut un
    `sf:Polygon` par zone ; OSM n'est qu'une source parmi d'autres). IRI : `entity_iri("<élément>#<rang>")`, rang du
    polygone dans le WKT d'osm2rdf (stable, le dump est figé) ;
  - libellé (`rdfs:label`) : le nom OSM, sinon un libellé composé en français et en anglais (type d'entité, référence,
    étage) ;
  - provenance : l'élément OSM (`dcterms:source`), sa version (`owl:versionInfo`) et sa date (`dcterms:modified`) ;
  - inclusion : `geo:sfContains` d'une zone vers les entités qu'elle contient, repris des calculs d'osm2rdf
    (inclusion en plan, sans tenir compte de l'étage) ; pour un multipolygone découpé, l'inclusion va au polygone qui
    contient l'entité (shapely) ; une inclusion que la géométrie dément (entité à plus de 1 m de la zone) est
    écartée.
Graphe de navigation (sous-étape 2.6, module `navigation`) : les chemins navigables sont remplacés par leurs
tronçons et complétés par des liaisons déduites ; `geo:sfTouches` entre arêtes voisines ; `geo:sfIntersects` d'une
arête vers chaque zone qu'elle traverse (à un étage compatible) ; `passesBy` vers les points d'intérêt à moins de
5 m, au même étage et du même côté d'un mur (intérieur ou extérieur ; les entrées valent des deux côtés). La lecture des étiquettes (2.4) est dans `osm_tags`.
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
from .navigation import Edge, Network, build_network, declared_levels, is_indoor, levels_or_ground, projection
from .osm_tags import UNKNOWN, TagTranslator, Translated

#: espace (non standard) des relations topologiques calculées par osm2rdf
OSM2RDF_SF = Namespace('http://www.opengis.net/rdf#')
#: distance maximale entre une arête et un point d'intérêt qu'elle longe (passesBy), en mètres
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
        print('Récupération des données OSM…')
        osm_graph = Graph()
        osm_graph.parse(path, format='turtle')
        print('Données OSM récupérées.')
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
        (reports / 'osm-a-corriger.csv').write_text(to_fix, encoding='utf-8')
        print(translator.report()[0])
        print('\n'.join(entity_report))
        return data_graph

    def extra_metadata(self, raw: Graph, g: Graph) -> None:
        # Date de la dernière édition OSM présente dans l'extrait : borne inférieure de sa fraîcheur
        stamps = [str(o) for o in raw.objects(None, osm['meta/timestamp'])]
        if stamps:
            g.add((self.dataset, DCTERMS.modified, Literal(utc(max(stamps)), datatype=XSD.dateTime)))


###########################
# Classement
###########################

#: étiquettes d'une ligne qui en font un chemin navigable (liste d'origine, écrite en clé=valeur)
PATH_TAGS = {
    # Piétons
    'highway=footway', 'highway=pedestrian', 'highway=steps', 'highway=path', 'footway=sidewalk',
    'footway=crossing', 'footway=yes', 'sidewalk=both', 'sidewalk=left', 'sidewalk=right', 'sidewalk=yes',
    'foot=yes', 'foot=designated', 'foot=permissive',
    # Piétons - intérieur
    'highway=corridor', 'indoor=corridor', 'highway=elevator', 'elevator=yes', 'conveying=forward',
    'conveying=backward', 'conveying=reversible', 'escalator=yes',
    # Vélos
    'highway=cycleway', 'bicycle=yes', 'bicycle=designated', 'bicycle=permissive', 'cycleway=lane',
    'cycleway=track', 'cycleway=both', 'cycleway=left', 'cycleway=right', 'cycleway=shared', 'cycleway=opposite',
    'cycleway=opposite_lane', 'cycleway=opposite_track',
    # Skateboards
    'skating=yes',
    # Fauteuils roulants
    'wheelchair=yes', 'wheelchair=designated', 'wheelchair=limited', 'kerb=lowered', 'kerb=flush',
    'ramp:wheelchair=yes', 'tactile_paving=yes',
    # Quais des transports en commun (décision du 2026-12-08)
    'public_transport=platform', 'railway=platform', 'highway=platform',
}

#: voies où l'on marche sur la chaussée faute de trottoir séparé : praticables sauf `foot=no` ou `foot=use_sidepath` (décisions du 2026-12-08 et 09).
#: Elles gardent leur valeur `Highway`, que les conditions peuvent viser (« éviter la chaussée »).
WALKABLE_ROADS = {'service', 'residential', 'unclassified', 'living_street', 'track', 'tertiary', 'tertiary_link'}
#: grandes voies : praticables seulement avec un trottoir déclaré sur la voie, ou un accès piéton explicite
MAJOR_ROADS = {'primary', 'primary_link', 'secondary', 'secondary_link', 'trunk', 'trunk_link', 'motorway',
               'motorway_link'}
SIDEWALK_KEYS = ('sidewalk', 'sidewalk:both', 'sidewalk:left', 'sidewalk:right')
SIDEWALK_PRESENT = {'both', 'left', 'right', 'yes'}
FOOT_ALLOWED = {'yes', 'designated', 'permissive'}
#: walking on the way itself is not allowed; `use_sidepath`: pedestrians must use the separately mapped sidewalk
#: (decision of 2026-12-09)
FOOT_FORBIDDEN = {'no', 'use_sidepath'}


def is_navigable_line(tags: dict[str, str]) -> bool:
    """Une ligne OSM est-elle un chemin praticable à pied ? `foot=no` l'emporte toujours ; une grande voie ne l'est
    qu'avec un trottoir déclaré sur la voie (`sidewalk=separate` ne compte pas : le trottoir est alors un chemin à
    part) ou un accès piéton explicite ; une petite voie l'est toujours ; sinon, il faut une étiquette de cheminement
    (`PATH_TAGS`)."""
    if tags.get('foot') in FOOT_FORBIDDEN:
        return False
    highway = tags.get('highway')
    if highway in MAJOR_ROADS:
        return tags.get('foot') in FOOT_ALLOWED or any(tags.get(k) in SIDEWALK_PRESENT for k in SIDEWALK_KEYS)
    if highway in WALKABLE_ROADS:
        return True
    return any(f'{k}={v}' in PATH_TAGS for k, v in tags.items())
#: sur une way fermée, ces clés font une surface (bâtiment, salle, parc…) même avec `highway` ou `barrier`
AREA_KEYS = ('building', 'building:part', 'amenity', 'leisure', 'landuse', 'natural', 'indoor', 'room', 'shop',
             'man_made', 'parking', 'place')
#: étiquettes qui décrivent la structure d'une relation OSM, pas l'entité
RELATION_STRUCTURE_KEYS = {'type'}
#: ordre de préférence des clés pour choisir le type d'entité qui nomme une entité sans nom
KIND_KEY_PRIORITY = ('amenity', 'shop', 'office', 'healthcare', 'tourism', 'leisure', 'sport', 'emergency',
                     'public_transport', 'railway', 'highway', 'entrance', 'door', 'room', 'indoor', 'building',
                     'building:part', 'man_made', 'barrier', 'landuse', 'natural', 'place')
CLASS_LABELS = {
    piirrite.PointOfInterest: ("point d'intérêt", 'point of interest'),
    piirrite.PolylineOfInterest: ("polyligne d'intérêt", 'polyline of interest'),
    piirrite.NavigablePath: ('chemin navigable', 'navigable path'),
    piirrite.AreaOfInterest: ("zone d'intérêt", 'area of interest'),
}
LINK_KINDS = {'entrée': ('entrée', 'entrance'), 'ascenseur': ('ascenseur', 'elevator'),
              'escalier': ("cage d'escalier", 'stairwell')}
SF_TYPES = {'POINT': sf.Point, 'LINESTRING': sf.LineString, 'POLYGON': sf.Polygon, 'MULTIPOLYGON': sf.MultiPolygon}


@dataclass
class Entity:
    iri: URIRef
    cls: URIRef
    wkt: str
    tags: list[tuple[str, str]]
    element: URIRef                      # l'élément OSM d'origine


def shape_of(geometry_as_wkt: str) -> str:
    return geometry_as_wkt.split('(', 1)[0].strip().upper()


def closed_way_is_linear(tags: dict[str, str]) -> bool:
    """Une way fermée est-elle une boucle (ligne) plutôt qu'une surface, d'après les conventions OSM ?"""
    if tags.get('area') in ('yes', 'no'):
        return tags['area'] == 'no'
    if any(k in tags for k in AREA_KEYS):
        return False
    return ('highway' in tags and tags['highway'] != 'elevator') or 'barrier' in tags


def polygon_parts(geometry_as_wkt: str) -> list[str]:
    """`MULTIPOLYGON(((…)),((…),(…)))` → un `POLYGON((…))` par polygone (avec ses trous), coordonnées recopiées."""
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
    """La géométrie en Lambert-93 (mètres), pour les tolérances."""
    return transform(projection, geometry(geometry_as_wkt))


#: au-delà de cette distance, une inclusion calculée par osm2rdf est démentie par la géométrie et écartée
CONTAINMENT_TOLERANCE_M = 1.0


def containing_parts(b: 'Entity', parts: list['Entity']) -> list['Entity']:
    """Les polygones d'un multipolygone découpé qui contiennent `b` (osm2rdf a calculé l'inclusion sur le tout) :
    ceux qui le recouvrent, sinon celui qui en recouvre la plus grande part."""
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
    """`POLYGON((x y, …))` à un seul anneau → `LINESTRING(x y, …)`, coordonnées recopiées telles quelles."""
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
    """La géométrie WKT de l'élément, s'il en a exactement une."""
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
    """Les entités tirées d'un élément OSM : aucune, une, ou une par polygone d'un multipolygone."""
    tags = get_properties(element, osm_graph)
    if osm_type == 'relation':
        tags = [(k, v) for k, v in tags if k not in RELATION_STRUCTURE_KEYS]
    if not tags:
        stats[f'{osm_type} sans étiquette : ignoré'] += 1
        return []
    geometry_as_wkt = get_geometry(element, osm_graph)
    if geometry_as_wkt is None:
        stats[f'{osm_type} sans géométrie unique : ignoré'] += 1
        return []
    if not touches_outline(osm_type, geometry_as_wkt, outline):
        stats[f'{osm_type} hors du contour : ignoré'] += 1
        return []
    tag_dict = dict(tags)
    shape = shape_of(geometry_as_wkt)
    if osm_type == 'way' and shape == 'POLYGON' and closed_way_is_linear(tag_dict):
        line = ring_as_linestring(geometry_as_wkt)
        if line:
            geometry_as_wkt, shape = line, 'LINESTRING'
            stats['way fermée linéaire : polygone rendu en ligne'] += 1
    cls = classify(osm_type, shape, tag_dict)
    if cls is None:
        stats[f'{osm_type} de géométrie {shape} : ignoré'] += 1
        return []
    stats[f'{osm_type} → {str(cls).split("#")[1]}'] += 1
    if shape == 'MULTIPOLYGON':
        parts = polygon_parts(geometry_as_wkt)
        if len(parts) > 1:
            stats[f'{osm_type} multipolygone découpé en zones indépendantes'] += 1
            stats['zones issues du découpage des multipolygones'] += len(parts)
            return [Entity(entity_iri(f'{element}#{n}'), cls, part, tags, element) for n, part in enumerate(parts, 1)]
        geometry_as_wkt = parts[0]
        stats[f'{osm_type} multipolygone à un seul polygone : rendu en polygone'] += 1
    return [Entity(entity_iri(str(element)), cls, geometry_as_wkt, tags, element)]


###########################
# Libellés, provenance, écriture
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
    """« Liaison déduite (entrée, intérieur) : Bâtiment Ada Byron » / « Derived connection (entrance, …): … »."""
    plain = next((str(l) for l in source_labels if not l.language), None)
    by_lang = {l.language: str(l) for l in source_labels if l.language}
    kind_fr, kind_en = LINK_KINDS[edge.kind]
    detail_en = {'intérieur': 'indoor', 'extérieur': 'outdoor'}.get(edge.detail, edge.detail)
    return [Literal(f'Liaison déduite ({kind_fr}, {edge.detail}) : {by_lang.get("fr", plain)}', lang='fr'),
            Literal(f'Derived connection ({kind_en}, {detail_en}): {by_lang.get("en", plain)}', lang='en')]


def utc(stamp: str) -> str:
    """Les dates OSM sont en UTC ; osm2rdf omet le fuseau horaire."""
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
# Graphe de navigation : écriture et contexte
###########################

def write_network(network: Network, osm_graph: Graph, translator: TagTranslator, vocabulary: Graph,
                  label_of: dict[URIRef, list[Literal]], g: Graph) -> None:
    translated: dict[URIRef, Translated] = {}
    n = len(network.edges)
    for count, ed in enumerate(network.edges):
        if ed.kind == 'tronçon':
            # une seule traduction (comptée dans le rapport) par chemin OSM, copiée sur chacun de ses tronçons
            if ed.source.iri not in translated:
                translated[ed.source.iri] = translator.translate(ed.tags)
            write_entity(g, ed.iri, piirrite.NavigablePath, ed.wkt, translated[ed.source.iri], translator,
                         label_of[ed.source.iri])
            write_provenance(g, ed.iri, ed.source.element, osm_graph)
        else:
            write_entity(g, ed.iri, piirrite.NavigablePath, ed.wkt, translator.translate(ed.tags, count=False),
                         translator, link_labels(ed, label_of[ed.source.iri]))
            g.add((ed.iri, PROV.wasDerivedFrom, ed.source.iri))
        for other in ed.touches:
            g.add((ed.iri, geo.sfTouches, other))
        display_progress_bar(count, n, message=f'des {n} arêtes écrites…')
    print()


def edge_shape(ed: Edge):
    pts = [tuple(map(float, c.split())) for c in ed.coords]
    return Point(pts[0]) if len(set(pts)) == 1 else LineString(pts)


def add_context_links(network: Network, areas: list[Entity], g: Graph, stats: Counter) -> None:
    """geo:sfIntersects d'une arête vers chaque zone dont elle traverse l'intérieur, à un étage compatible
    (une zone sans étage déclaré, comme un bâtiment, vaut pour tous les étages)."""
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
                stats['arête → zone traversée (geo:sfIntersects)'] += 1


def edge_side(ed: Edge) -> bool | None:
    """True à l'intérieur, False à l'extérieur, None des deux côtés. Une liaison d'entrée traverse le mur ; une liaison
    d'ascenseur ou d'escalier est toujours intérieure."""
    if ed.kind == 'entrée':
        return None
    return ed.kind in ('ascenseur', 'escalier') or is_indoor(dict(ed.tags))


def point_sides(points: list[Entity], areas: list[Entity]) -> list[bool | None]:
    """Côté de chaque point : None pour une entrée ou une porte (elle est dans le mur), True pour un point étiqueté
    `indoor` ou posé dans l'emprise d'un bâtiment, False sinon (un banc contre la façade est dehors)."""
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
    """passesBy d'une arête vers chaque point d'intérêt à moins de PASSES_BY_DISTANCE mètres, au même étage et du même
    côté d'un mur (intérieur ou extérieur, voir `edge_side` et `point_sides`) : un couloir ne longe pas un banc posé
    dehors contre la façade."""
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
                    stats['passesBy écartés : point et arête de part et d’autre d’un mur'] += 1
                    continue
                g.add((ed.iri, piirrite.passesBy, points[k].iri))
                stats['passesBy'] += 1


def fix_list(network: Network, label_of: dict[URIRef, list[Literal]]) -> str:
    out = io.StringIO()
    w = csv.writer(out, lineterminator='\n')
    w.writerow(['element_osm', 'probleme', 'libelle'])
    for e, problem in sorted(network.to_fix, key=lambda x: (x[1], str(x[0].element))):
        w.writerow([str(e.element), problem, str(label_of[e.iri][0])])
    return out.getvalue()


###########################
# Traduction
###########################

def use_osm_data_to_fill_in_data_graph(
        osm_graph: Graph,
        translator: TagTranslator,
        vocabulary: Graph,
        data_graph: Graph,
        outline: BaseGeometry | None = None
) -> tuple[list[str], str]:
    """Remplit `data_graph` ; renvoie le rapport sur les entités et la liste CSV des éléments à corriger dans OSM."""
    stats: Counter = Counter()
    parts_of: dict[URIRef, list[Entity]] = {}       # élément OSM → ses entités (plusieurs : multipolygone découpé)

    # Passe 1 : nodes, ways, relations
    for osm_type in ('node', 'way', 'relation'):
        elements = sorted(s for s in set(osm_graph.subjects(RDF.type, osm[osm_type])) if isinstance(s, URIRef))
        n = len(elements)
        for count, element in enumerate(elements):
            found = make_entities(element, osm_type, osm_graph, stats, outline)
            if found:
                parts_of[element] = found
            display_progress_bar(count, n, message=f'des {n} {osm_type}s OSM lus…')
        print()

    entities = [e for found in parts_of.values() for e in found]
    by_class = {c: [e for e in entities if e.cls == c] for c in CLASS_LABELS}
    points, paths, areas = by_class[piirrite.PointOfInterest], by_class[piirrite.NavigablePath], \
        by_class[piirrite.AreaOfInterest]
    label_of = {e.iri: labels(dict(e.tags), e.cls, translator, vocabulary) for e in entities}

    # Passe 2 : entités autres que les chemins navigables (ceux-ci sont remplacés par leurs tronçons)
    for e in entities:
        if e.cls != piirrite.NavigablePath:
            write_entity(data_graph, e.iri, e.cls, e.wkt, translator.translate(e.tags), translator, label_of[e.iri])
            write_provenance(data_graph, e.iri, e.element, osm_graph)

    # Passe 3 : graphe de navigation
    print('Construction du graphe de navigation…')
    network = build_network(paths, points, areas)
    write_network(network, osm_graph, translator, vocabulary, label_of, data_graph)

    # Passe 4 : inclusions calculées par osm2rdf (une way navigable est remplacée par ses tronçons)
    for s, o in osm_graph.subject_objects(OSM2RDF_SF.sfContains):
        containers, contained = parts_of.get(s), parts_of.get(o)
        if not containers or not contained or s == o or containers[0].cls != piirrite.AreaOfInterest:
            continue
        for b in contained:
            targets = [ed.iri for ed in network.segments_of[b.iri]] if b.cls == piirrite.NavigablePath else [b.iri]
            for a in containing_parts(b, containers):
                # OSM n'est qu'une source : une inclusion que la géométrie dément (à plus de 1 m) est écartée
                if metric(a.wkt).distance(metric(b.wkt)) > CONTAINMENT_TOLERANCE_M:
                    stats['inclusions osm2rdf démenties par la géométrie : écartées'] += 1
                    continue
                for t in targets:
                    data_graph.add((a.iri, geo.sfContains, t))
                    stats['inclusions (geo:sfContains)'] += 1

    # Passe 5 : contexte et points d'intérêt longés, par arête et par étage
    print('Zones traversées et points d\'intérêt longés…')
    add_context_links(network, areas, data_graph, stats)
    add_passes_by(network, points, areas, data_graph, stats)

    named = sum(1 for e in entities if dict(e.tags).get('name', '').strip() not in UNKNOWN)
    lines = [f'Entités OSM : {len(entities)} (dont {named} nommées dans OSM, {len(entities) - named} à libellé composé)']
    lines += [f'{k} : {n}' for k, n in sorted(stats.items())]
    lines += ['', 'Graphe de navigation :'] + [f'{k} : {n}' for k, n in sorted(network.stats.items())]
    lines += [f'éléments à corriger dans OSM : {len(network.to_fix)} (ABox/reports/osm-a-corriger.csv)']
    return lines, fix_list(network, label_of)
