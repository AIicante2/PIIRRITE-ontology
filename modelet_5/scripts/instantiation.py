"""Generates the ABox of modelet 5: one file per source, a single queried graph for the whole environment.

Outputs (in the modelet):
  ABox/environment/<source>.ttl   triples of a source           -> graph …/graph/environment (merge of all the
                                                                  sources, the only queried graph of the environment)
  ABox/derived/context-links.ttl  edge -> zone context links (pollen, weather), recomputed at every assembly
                                                               -> graph …/graph/environment
  ABox/metadata/<source>.ttl      description of this source    -> graph …/graph/metadata
                                  (dataset …/data/dataset/<source>, part of …/graph/environment)
  ABox.trig                      all the named graphs, for loading into Fuseki
  ABox.ttl                        union of all the graphs, for Protégé and publication

Usage, from the root of the repository:
  python -m modelet_5.scripts.instantiation               # all the sources
  python -m modelet_5.scripts.instantiation pollen meteo  # only these sources, then reassembly
  python -m modelet_5.scripts.instantiation --assemble    # reassembly only

The template profiles (`ABox/templates.ttl`, former personas) are no longer assembled: they only apply to the map of
the mock-up and will be rewritten together with its environment.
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
    """The triples of `g` as pyoxigraph terms, sorted by subject (so that Turtle groups the properties of an entity).
    ox.parse keeps literals as they are, unlike ox.Store, which rewrites xsd:dateTimeStamp."""
    return sorted(ox.parse(g.serialize(format='nt', encoding='utf-8'), format=ox.RdfFormat.N_TRIPLES),
                  key=lambda t: (str(t.subject), str(t.predicate), str(t.object)))


def write_turtle(g: Graph, path: Path) -> None:
    """Writes `g` as Turtle with pyoxigraph: the rdflib serialiser takes tens of minutes on the OSM graph."""
    prefixes = {prefix: str(ns) for prefix, ns in init_graph().namespaces() if prefix}
    ox.serialize(sorted_triples(g), path, format=ox.RdfFormat.TURTLE, prefixes=prefixes)


def build_source(source_id: str, context: BuildContext) -> None:
    source = SOURCES[source_id]
    print(f'\n=== Source "{source_id}" ({source.dataset}) -> {source.graph}')
    raw = source.load(context)
    data = source.build(raw, context)
    meta = source.describe(raw, data, context)

    out = ABOX_DIR / source.family / f'{source.id}.ttl'
    out.parent.mkdir(parents=True, exist_ok=True)
    write_turtle(data, out)
    meta_out = ABOX_DIR / 'metadata' / f'{source.id}.ttl'
    meta_out.parent.mkdir(parents=True, exist_ok=True)
    write_turtle(meta, meta_out)
    print(f'{len(data)} triples written to {out.relative_to(MODELET)}')


def environment_metadata(sources: list[str]) -> Graph:
    """The merged graph of the environment, described as a dataset made of those of the sources."""
    g = init_graph()
    env = ENVIRONMENT_GRAPH
    g.add((env, RDF.type, DCAT.Dataset))
    g.add((env, DCTERMS.title, Literal("Environnement du campus (carte et contexte)", lang='fr')))
    g.add((env, DCTERMS.title, Literal('Campus environment (map and context)', lang='en')))
    g.add((env, DCTERMS.description, Literal(
        "Fusion de toutes les sources de l'environnement : c'est le seul graphe interrogé pour le calcul "
        "d'itinéraire et le matching. Chaque source est décrite comme un jeu de données à part (dcterms:hasPart).",
        lang='fr')))
    g.add((env, DCTERMS.description, Literal(
        'Merge of all the sources of the environment: it is the only graph queried for route computation and '
        'matching. Each source is described as a separate dataset (dcterms:hasPart).', lang='en')))
    # A database that contains OpenStreetMap data is a derivative database: ODbL for the whole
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
    """The edge → context zone links, computed during assembly: a dataset derived from the sources."""
    g = init_graph()
    ds = LINKS_DATASET
    g.add((ds, RDF.type, DCAT.Dataset))
    g.add((ds, DCTERMS.isPartOf, ENVIRONMENT_GRAPH))
    g.add((ds, DCTERMS.title, Literal('Arêtes et zones de contexte traversées (liens déduits)', lang='fr')))
    g.add((ds, DCTERMS.title, Literal('Edges and the context zones they cross (derived links)', lang='en')))
    g.add((ds, DCTERMS.description, Literal(
        "piirrite:isContextualisedBy (et geo:sfIntersects, dont il est un cas particulier) de chaque arête du graphe "
        "de navigation vers chaque zone de contexte (pollen, météo) dont elle traverse l'intérieur : l'arête hérite des "
        "valeurs de la zone. Règle de dérivation : rules/context-links.rq ; "
        "recalculé à chaque assemblage.", lang='fr')))
    g.add((ds, DCTERMS.description, Literal(
        'piirrite:isContextualisedBy (and geo:sfIntersects, of which it is a special case) from each edge of the '
        'navigation graph to each context zone (pollen, weather) whose interior it crosses: the edge inherits the '
        'values of the zone. Derivation rule: rules/context-links.rq; recomputed at every assembly.', lang='en')))
    g.add((ds, DCTERMS.license, ODBL))
    for source_id in sources:
        g.add((ds, PROV.wasDerivedFrom, SOURCES[source_id].dataset))
    g.add((ds, PROV.generatedAtTime, Literal(utc_now().isoformat(timespec='seconds'), datatype=XSD.dateTimeStamp)))
    g.add((ds, URIRef('http://rdfs.org/ns/void#triples'), Literal(len(links), datatype=XSD.integer)))
    return g


def assemble() -> None:
    """Gathers all the files of ABox/ into ABox.trig (named graphs) and ABox.ttl (union)."""
    dataset = Dataset()
    prefixes = {prefix: str(ns) for prefix, ns in init_graph().namespaces() if prefix}
    parts: list[tuple[URIRef, Path]] = []
    env_sources = []
    for path in sorted((ABOX_DIR / 'environment').glob('*.ttl')):
        if path.stem not in SOURCES or SOURCES[path.stem].graph != ENVIRONMENT_GRAPH:
            raise SystemExit(f'Unexpected file in ABox/environment: {path.name}')
        parts.append((ENVIRONMENT_GRAPH, path))
        env_sources.append(path.stem)
    for path in sorted((ABOX_DIR / 'metadata').glob('*.ttl')):
        parts.append((METADATA_GRAPH, path))

    for graph_iri, path in parts:
        dataset.graph(graph_iri).parse(path, format='turtle')

    # Links between sources (OSM edges → pollen and weather zones), recomputed at every assembly
    # (`dataset.graph(…)` is costly with rdflib: it is fetched once, never in a loop)
    env_graph = dataset.graph(ENVIRONMENT_GRAPH)
    links = derive_context_links(env_graph)
    LINKS_FILE.parent.mkdir(parents=True, exist_ok=True)
    write_turtle(links, LINKS_FILE)
    for triple in links:
        env_graph.add(triple)
    print(f'{len(links)} edge → context zone links written to {LINKS_FILE.relative_to(MODELET)}')

    meta = environment_metadata(env_sources) + links_metadata(links, env_sources)
    meta_graph = dataset.graph(METADATA_GRAPH)
    for triple in meta:
        meta_graph.add(triple)

    # Written by pyoxigraph: the TriG/Turtle serialiser of rdflib takes more than half an hour on ~470,000 triples,
    # pyoxigraph a few seconds. Without going through an ox.Store, which normalises literals (it rewrites
    # xsd:dateTimeStamp as xsd:dateTime): ox.parse then ox.serialize keep the terms as they are. Triples are sorted by
    # subject, so that Turtle groups the properties of an entity.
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
    print('\nAssembled graphs:')
    for g in sorted(dataset.graphs(), key=lambda g: str(g.identifier)):
        if len(g):
            print(f'  {len(g):8}  {g.identifier}')
    print(f'ABox.trig and ABox.ttl written ({len(set(triples))} triples in the union).')


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('sources', nargs='*', help=f'sources to regenerate among {", ".join(SOURCES)} (default: all)')
    parser.add_argument('--assemble', action='store_true', help='reassemble without regenerating any source')
    args = parser.parse_args()
    unknown = set(args.sources) - set(SOURCES)
    if unknown:
        parser.error(f'unknown source(s): {", ".join(sorted(unknown))}')

    if not args.assemble:
        vocabulary = Graph()
        vocabulary.parse(GOT_FILE, format='turtle')
        context = BuildContext(vocabulary=vocabulary, generated_at=utc_now(), modelet_dir=MODELET)
        for source_id in args.sources or list(SOURCES):
            build_source(source_id, context)
    assemble()


if __name__ == '__main__':
    main()
