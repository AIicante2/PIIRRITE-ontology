"""Génère l'ABox du modelet 5 : un fichier par source, un seul graphe requêté pour tout l'environnement.

Sorties (dans le modelet) :
  ABox/environment/<source>.ttl   triplets d'une source        -> graphe …/graph/environment (fusion de toutes les
                                                                  sources, le seul graphe requêté de l'environnement)
  ABox/derived/context-links.ttl  liens de contexte arête -> zone (pollen, météo), recalculés à chaque assemblage
                                                               -> graphe …/graph/environment
  ABox/metadata/<source>.ttl      description de cette source  -> graphe …/graph/metadata
                                  (jeu de données …/data/dataset/<source>, partie de …/graph/environment)
  ABox.trig                      tous les graphes nommés, pour le chargement dans Fuseki
  ABox.ttl                        union de tous les graphes, pour Protégé et la publication

Usage, depuis la racine du dépôt :
  python -m modelet_5.scripts.instanciation               # toutes les sources
  python -m modelet_5.scripts.instanciation pollen meteo  # seulement ces sources, puis réassemblage
  python -m modelet_5.scripts.instanciation --assemble    # réassemblage seul

Les profils modèles (`ABox/templates.ttl`, anciens personas) ne sont plus assemblés depuis le 2026-11-12 : ils ne
valent que pour la carte de la maquette et seront réécrits à l'étape 8 (mode maquette), avec leur environnement.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import pyoxigraph as ox
from rdflib import Dataset, Graph, Literal, URIRef
from rdflib.namespace import DCAT, DCTERMS, PROV, RDF, XSD

from utilities.utilities import get_current_path

from .sources import SOURCES
from .sources.base import ENVIRONMENT_GRAPH, METADATA_GRAPH, ODBL, BuildContext, datasets, init_graph, utc_now
from .sources.context import derive_context_links

MODELET = Path(get_current_path()).parent
ABOX_DIR = MODELET / 'ABox'
GOT_FILE = MODELET / 'GoT.ttl'
LINKS_FILE = ABOX_DIR / 'derived' / 'context-links.ttl'
LINKS_DATASET = datasets['context-links']


def sorted_triples(g: Graph) -> list:
    """Les triplets de `g` en termes pyoxigraph, triés par sujet (le Turtle regroupe ainsi les propriétés d'une
    entité). ox.parse garde les littéraux tels quels, contrairement à ox.Store qui réécrit xsd:dateTimeStamp."""
    return sorted(ox.parse(g.serialize(format='nt', encoding='utf-8'), format=ox.RdfFormat.N_TRIPLES),
                  key=lambda t: (str(t.subject), str(t.predicate), str(t.object)))


def write_turtle(g: Graph, path: Path) -> None:
    """Écrit `g` en Turtle avec pyoxigraph : le sérialiseur de rdflib met des dizaines de minutes sur le graphe OSM."""
    prefixes = {prefix: str(ns) for prefix, ns in init_graph().namespaces() if prefix}
    ox.serialize(sorted_triples(g), path, format=ox.RdfFormat.TURTLE, prefixes=prefixes)


def build_source(source_id: str, context: BuildContext) -> None:
    source = SOURCES[source_id]
    print(f'\n=== Source « {source_id} » ({source.dataset}) -> {source.graph}')
    raw = source.load(context)
    data = source.build(raw, context)
    meta = source.describe(raw, data, context)

    out = ABOX_DIR / source.family / f'{source.id}.ttl'
    out.parent.mkdir(parents=True, exist_ok=True)
    write_turtle(data, out)
    meta_out = ABOX_DIR / 'metadata' / f'{source.id}.ttl'
    meta_out.parent.mkdir(parents=True, exist_ok=True)
    write_turtle(meta, meta_out)
    print(f'{len(data)} triplets écrits dans {out.relative_to(MODELET)}')


def environment_metadata(sources: list[str]) -> Graph:
    """Le graphe fusionné de l'environnement, décrit comme un jeu de données formé de ceux des sources."""
    g = init_graph()
    env = ENVIRONMENT_GRAPH
    g.add((env, RDF.type, DCAT.Dataset))
    g.add((env, DCTERMS.title, Literal("Environnement du campus (carte et contexte)", lang='fr')))
    g.add((env, DCTERMS.title, Literal('Campus environment (map and context)', lang='en')))
    g.add((env, DCTERMS.description, Literal(
        "Fusion de toutes les sources de l'environnement : c'est le seul graphe interrogé pour le calcul "
        "d'itinéraire et le matching. Chaque source est décrite comme un jeu de données à part (dcterms:hasPart).",
        lang='fr')))
    # Une base qui contient des données OpenStreetMap est une base dérivée : ODbL pour l'ensemble
    g.add((env, DCTERMS.license, ODBL))
    g.add((env, DCTERMS.rights, Literal(
        'Contient des données OpenStreetMap © contributeurs OpenStreetMap, sous licence ODbL 1.0 ; les autres '
        'jeux de données de ce graphe sont décrits par leur propre notice (dcterms:hasPart).', lang='fr')))
    g.add((env, DCTERMS.rights, Literal(
        'Contains OpenStreetMap data © OpenStreetMap contributors, licensed under ODbL 1.0; the other datasets of '
        'this graph are described by their own notice (dcterms:hasPart).', lang='en')))
    for source_id in sources:
        g.add((env, DCTERMS.hasPart, SOURCES[source_id].dataset))
    g.add((env, DCTERMS.hasPart, LINKS_DATASET))
    return g


def links_metadata(links: Graph, sources: list[str]) -> Graph:
    """Les liens arête → zone de contexte, calculés à l'assemblage : un jeu de données dérivé des sources."""
    g = init_graph()
    ds = LINKS_DATASET
    g.add((ds, RDF.type, DCAT.Dataset))
    g.add((ds, DCTERMS.isPartOf, ENVIRONMENT_GRAPH))
    g.add((ds, DCTERMS.title, Literal('Arêtes et zones de contexte traversées (liens déduits)', lang='fr')))
    g.add((ds, DCTERMS.title, Literal('Edges and the context zones they cross (derived links)', lang='en')))
    g.add((ds, DCTERMS.description, Literal(
        "piirrite:isContextualisedBy (et geo:sfIntersects, dont il est un cas particulier) de chaque arête du graphe "
        "de navigation vers chaque zone de contexte (pollen, météo) dont elle traverse l'intérieur : l'arête hérite des "
        "valeurs de la zone (piirrite:inheritsPropertyValue). Règle de dérivation : rules/context-links.rq ; "
        "recalculé à chaque assemblage.", lang='fr')))
    g.add((ds, DCTERMS.license, ODBL))
    for source_id in sources:
        g.add((ds, PROV.wasDerivedFrom, SOURCES[source_id].dataset))
    g.add((ds, PROV.generatedAtTime, Literal(utc_now().isoformat(timespec='seconds'), datatype=XSD.dateTimeStamp)))
    g.add((ds, URIRef('http://rdfs.org/ns/void#triples'), Literal(len(links), datatype=XSD.integer)))
    return g


def assemble() -> None:
    """Rassemble tous les fichiers de ABox/ en ABox.trig (graphes nommés) et ABox.ttl (union)."""
    dataset = Dataset()
    prefixes = {prefix: str(ns) for prefix, ns in init_graph().namespaces() if prefix}
    parts: list[tuple[URIRef, Path]] = []
    env_sources = []
    for path in sorted((ABOX_DIR / 'environment').glob('*.ttl')):
        if path.stem not in SOURCES or SOURCES[path.stem].graph != ENVIRONMENT_GRAPH:
            raise SystemExit(f'Fichier inattendu dans ABox/environment : {path.name}')
        parts.append((ENVIRONMENT_GRAPH, path))
        env_sources.append(path.stem)
    for path in sorted((ABOX_DIR / 'metadata').glob('*.ttl')):
        parts.append((METADATA_GRAPH, path))

    for graph_iri, path in parts:
        dataset.graph(graph_iri).parse(path, format='turtle')

    # Liens entre sources (arêtes OSM → zones pollen et météo), recalculés à chaque assemblage
    # (`dataset.graph(…)` est coûteux avec rdflib : on le récupère une seule fois, jamais dans une boucle)
    env_graph = dataset.graph(ENVIRONMENT_GRAPH)
    links = derive_context_links(env_graph)
    LINKS_FILE.parent.mkdir(parents=True, exist_ok=True)
    write_turtle(links, LINKS_FILE)
    for triple in links:
        env_graph.add(triple)
    print(f'{len(links)} liens arête → zone de contexte écrits dans {LINKS_FILE.relative_to(MODELET)}')

    meta = environment_metadata(env_sources) + links_metadata(links, env_sources)
    meta_graph = dataset.graph(METADATA_GRAPH)
    for triple in meta:
        meta_graph.add(triple)

    # Écriture par pyoxigraph : le sérialiseur TriG/Turtle de rdflib met plus d'une demi-heure sur ~470 000 triplets
    # (2026-11-12), pyoxigraph quelques secondes. Sans passer par un ox.Store, qui normalise les littéraux (il réécrit
    # xsd:dateTimeStamp en xsd:dateTime) : ox.parse puis ox.serialize gardent les termes tels quels. Triplets triés
    # par sujet, pour que le Turtle regroupe les propriétés d'une entité.
    quads, triples = [], []
    for g in sorted(dataset.graphs(), key=lambda g: str(g.identifier)):
        if len(g) and isinstance(g.identifier, URIRef):
            graph = ox.NamedNode(str(g.identifier))
            parsed = sorted_triples(g)
            quads += [ox.Quad(t.subject, t.predicate, t.object, graph) for t in parsed]
            triples += parsed
    ox.serialize(quads, MODELET / 'ABox.trig', format=ox.RdfFormat.TRIG, prefixes=prefixes)
    ox.serialize(sorted(set(triples), key=lambda t: (str(t.subject), str(t.predicate), str(t.object))),
                 MODELET / 'ABox.ttl', format=ox.RdfFormat.TURTLE, prefixes=prefixes)
    print('\nGraphes assemblés :')
    for g in sorted(dataset.graphs(), key=lambda g: str(g.identifier)):
        if len(g):
            print(f'  {len(g):8}  {g.identifier}')
    print(f'ABox.trig et ABox.ttl écrits ({len(set(triples))} triplets dans l\'union).')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('sources', nargs='*', help=f'sources à régénérer parmi {", ".join(SOURCES)} (défaut : toutes)')
    parser.add_argument('--assemble', action='store_true', help='réassembler sans régénérer de source')
    args = parser.parse_args()
    unknown = set(args.sources) - set(SOURCES)
    if unknown:
        parser.error(f'source(s) inconnue(s) : {", ".join(sorted(unknown))}')

    if not args.assemble:
        vocabulary = Graph()
        vocabulary.parse(GOT_FILE, format='turtle')
        context = BuildContext(vocabulary=vocabulary, generated_at=utc_now(), modelet_dir=MODELET)
        for source_id in args.sources or list(SOURCES):
            build_source(source_id, context)
    assemble()


if __name__ == '__main__':
    main()
