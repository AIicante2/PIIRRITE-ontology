"""Outils communs aux sources de contexte dynamique (pollen, météo ; demain, des flux d'API).

Une zone de contexte est une `piirrite:AreaOfInterest` d'IRI opaque (`base.entity_iri`), typée par son
`saref:FeatureKind` (`pcv:PollenZone`, `pcv:WeatherZone`). Ses valeurs sont des `saref:PropertyValue` typées d'après
la fiche de leur propriété (`scripts/data/vocabulary/properties.csv` : type, unité QUDT), chacune avec sa fenêtre de
validité (`piirrite:hasTemporalValidity` → `time:Interval`, bornes `time:Instant`). Aucun nœud blanc (D4) :
  <zone>/value/<Propriété>[/<instant>]     valeur (datée quand la zone porte une série)
  <zone>/validity[/<instant>]              fenêtre de validité
  <zone>/instant/<instant>                 borne (partagée entre deux fenêtres qui se suivent)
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
    """Les fiches des propriétés d'une source, par nom de champ des données brutes."""
    return {r['key']: Field(r['key'], pcv[r['name']], r['datatype'], r['unit'])
            for r in read_csv('properties.csv') if r['source'] == source_id}


def value_labels(key: str) -> dict[str, tuple[str, str]]:
    """Libellés FR/EN des valeurs admises d'une énumération."""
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


#: types des zones de contexte vers lesquelles les arêtes sont reliées à l'assemblage
CONTEXT_KINDS = (pcv.PollenZone, pcv.WeatherZone)


def derive_context_links(env: Graph) -> Graph:
    """Lien de contexte de chaque arête (NavigablePath) vers chaque zone de contexte dont elle traverse l'intérieur :
    `piirrite:isContextualisedBy` (l'arête hérite des valeurs de la zone, `piirrite:inheritsPropertyValue`) et
    `geo:sfIntersects`, dont il est un cas particulier (écrit aussi, les requêtes tournant sans raisonneur).

    C'est la mise en œuvre de la règle publiée avec l'ontologie, `rules/context-links.rq` (SPARQL CONSTRUCT,
    `geof:relate` en T********), avec un index spatial au lieu de la comparaison de toutes les paires ; XCQ_D6 vérifie
    que les deux donnent les mêmes liens.

    Les arêtes et les zones viennent de sources différentes : le lien est calculé sur l'environnement assemblé et
    écrit dans un fichier dérivé à part. Une zone de contexte n'a pas d'étage : elle vaut pour tous les étages (savoir
    si une arête intérieure est exposée à la pluie ou au pollen relève des règles d'environnement, O8).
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
