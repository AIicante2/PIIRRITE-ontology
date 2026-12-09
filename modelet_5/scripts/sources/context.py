"""Tools shared by the dynamic context sources (pollen, weather; API feeds tomorrow).

A context zone is a `piirrite:AreaOfInterest` with an opaque IRI (`base.entity_iri`), typed by its
`saref:FeatureKind` (`pcv:PollenZone`, `pcv:WeatherZone`). Its values are `saref:PropertyValue`s typed after the
record of their property (`scripts/data/vocabulary/properties.csv`: datatype, QUDT unit), each with its validity
window (`piirrite:hasTemporalValidity` → `time:Interval`, bounds `time:Instant`). No blank node:
  <zone>/value/<Property>[/<instant>]      value (dated when the zone carries a series)
  <zone>/validity[/<instant>]              validity window
  <zone>/instant/<instant>                 bound (shared by two consecutive windows)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, RDF, RDFS, XSD
from shapely import wkt as shapely_wkt
from shapely.geometry import Point
from shapely.strtree import STRtree

from ..creation import read_csv
from .base import geo, init_graph, pcv, piirrite, saref, sf, time

unit = Namespace('http://qudt.org/vocab/unit/')


@dataclass(frozen=True)
class Field:
    key: str
    prop: URIRef
    datatype: str
    unit: str


def fields(source_id: str) -> dict[str, Field]:
    """The property records of a source, by field name of the raw data."""
    return {r['key']: Field(r['key'], pcv[r['name']], r['datatype'], r['unit'])
            for r in read_csv('properties.csv') if r['source'] == source_id}


def value_labels(key: str) -> dict[str, tuple[str, str]]:
    """FR/EN labels of the allowed values of an enumeration."""
    return {r['value']: (r['label_fr'], r['label_en']) for r in read_csv('values.csv') if r['key'] == key}


def literal(f: Field, raw) -> Literal:
    if f.datatype == 'decimal':
        return Literal(Decimal(str(raw)))
    if f.datatype == 'integer':
        return Literal(int(raw))
    return Literal(str(raw))


def add_zone(g: Graph, zone: URIRef, kind: URIRef, polygon_wkt: str, labels: tuple[str, str],
             dataset: URIRef) -> None:
    g.add((zone, RDF.type, piirrite.AreaOfInterest))
    g.add((zone, saref.hasFeatureKind, kind))
    geometry = URIRef(f'{zone}/geometry')
    g.add((zone, geo.hasGeometry, geometry))
    g.add((geometry, RDF.type, sf.Polygon))
    g.add((geometry, geo.asWKT, Literal(polygon_wkt, datatype=geo.wktLiteral)))
    g.add((zone, RDFS.label, Literal(labels[0], lang='fr')))
    g.add((zone, RDFS.label, Literal(labels[1], lang='en')))
    g.add((zone, DCTERMS.source, dataset))


def stamp(t: date | datetime) -> str:
    return t.isoformat(timespec='seconds') if isinstance(t, datetime) else t.isoformat()


def add_interval(g: Graph, zone: URIRef, begin: date | datetime, end: date | datetime, in_series: bool) -> URIRef:
    interval = URIRef(f'{zone}/validity' + (f'/{stamp(begin)}' if in_series else ''))
    g.add((interval, RDF.type, time.Interval))
    for link, t in ((time.hasBeginning, begin), (time.hasEnd, end)):
        instant = URIRef(f'{zone}/instant/{stamp(t)}')
        g.add((interval, link, instant))
        g.add((instant, RDF.type, time.Instant))
        if isinstance(t, datetime):
            g.add((instant, time.inXSDDateTimeStamp, Literal(stamp(t), datatype=XSD.dateTimeStamp)))
        else:
            g.add((instant, time.inXSDDate, Literal(t, datatype=XSD.date)))
    return interval


#: kinds of the context zones that edges are linked to during assembly
CONTEXT_KINDS = (pcv.PollenZone, pcv.WeatherZone)


def derive_context_links(env: Graph) -> Graph:
    """Context link from each edge (NavigablePath) to each context zone whose interior it crosses:
    `piirrite:isContextualisedBy` (the edge inherits the values of the zone) and
    `geo:sfIntersects`, of which it is a special case (also written, since queries run without a reasoner).

    This implements the rule published with the ontology, `rules/context-links.rq` (SPARQL CONSTRUCT,
    `geof:relate` with T********), with a spatial index instead of comparing every pair; XCQ_D6 checks that both give
    the same links.

    Edges and zones come from different sources: the link is computed on the assembled environment and written to a
    separate derived file. A context zone has no level: it applies to every level (whether an indoor edge is exposed
    to rain or pollen is a matter for environment rules).
    """
    def shape(e: URIRef):
        s = shapely_wkt.loads(str(next(env.objects(next(env.objects(e, geo.hasGeometry)), geo.asWKT))))
        return Point(s.coords[0]) if s.geom_type == 'LineString' and s.length == 0 else s

    zones = sorted({z for k in CONTEXT_KINDS for z in env.subjects(saref.hasFeatureKind, k)})
    shapes = [shape(z) for z in zones]
    tree = STRtree(shapes)
    g = init_graph()
    for e in sorted(env.subjects(RDF.type, piirrite.NavigablePath)):
        s = shape(e)
        for k in tree.query(s, predicate='intersects'):
            if s.relate_pattern(shapes[k], 'T********'):
                g.add((e, piirrite.isContextualisedBy, zones[k]))
                g.add((e, geo.sfIntersects, zones[k]))
    return g


def add_value(g: Graph, zone: URIRef, f: Field, raw, interval: URIRef, suffix: str = '') -> URIRef:
    pv = URIRef(f'{zone}/value/{str(f.prop).split("#")[-1]}' + (f'/{suffix}' if suffix else ''))
    g.add((zone, saref.hasPropertyValue, pv))
    g.add((pv, RDF.type, saref.PropertyValue))
    g.add((pv, saref.isValueOfProperty, f.prop))
    g.add((pv, saref.hasValue, literal(f, raw)))
    if f.unit:
        g.add((pv, saref.isMeasuredIn, unit[f.unit]))
    g.add((pv, piirrite.hasTemporalValidity, interval))
    return pv
