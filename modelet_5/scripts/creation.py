"""Generates the SKOS vocabulary of modelet 5 (GoT.ttl), without any network access.

Inputs, frozen in the modelet:
  scripts/data/osm.ttl                     OSM keys and values actually present on the campus
  scripts/data/vocabulary/properties.csv   records of the curated properties (OSM, navigation graph, weather,
                                           pollen): datatype, unit, labels
  scripts/data/vocabulary/kinds.csv        entity kinds, one per key=value tag that classifies an entity
  scripts/data/vocabulary/values.csv       allowed values of the enumerations that do not classify an entity
  scripts/data/vocabulary/osm_wiki.json    definitions from the OSM wiki (EN, FR), frozen by fetch_osm_wiki.py
                                           (CC BY-SA 2.0, attributed to the revision of each page)

Licence of the vocabulary produced: CC BY-SA 4.0.

Outputs:
  GoT.ttl                                  the vocabulary (graph …/vocabulary)
  scripts/data/vocabulary/report.txt       uncurated keys, values outside enumerations, names resolved by hand
  scripts/data/vocabulary/mapping.csv      old names (P_*, K_*, S_*) -> new ones, with --mapping

Naming rules (flat names in pcv:, without a type prefix):
  - property: OSM key in CamelCase (addr:street -> AddrStreet), unless properties.csv imposes a name;
  - entity kind: name given by kinds.csv (e.g. amenity=bicycle_parking -> BicycleParking);
  - allowed value: name of the property + value in CamelCase (surface=asphalt -> SurfaceAsphalt).
  Two different concepts cannot have the same name: the generation stops and lists the collisions, to be resolved
  in the CSV files.

Usage, from the root of the repository:
  python -m modelet_5.scripts.creation [--mapping OLD_GoT.ttl]
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCTERMS, PROV, RDF, RDFS, SKOS

from utilities.utilities import get_current_path

piirrite = Namespace('https://w3id.org/piirrite/core#')
pcv = Namespace('https://w3id.org/piirrite/vocabulary#')
saref = Namespace('https://saref.etsi.org/core/')
qudt = Namespace('http://qudt.org/schema/qudt/')
unit = Namespace('http://qudt.org/vocab/unit/')
OSM_KEY = 'https://www.openstreetmap.org/wiki/Key:'
OSM_TAG = 'https://wiki.openstreetmap.org/wiki/Tag:'
OSM_WIKI_KEY = 'https://wiki.openstreetmap.org/wiki/Key:'
DATASET = 'https://w3id.org/piirrite/data/dataset/'   # dataset of a source (sources/base.py)
DATASET_OF = {'navigation': 'osm'}                    # properties computed on the graph drawn from another source

MODELET = Path(get_current_path()).parent
DATA = MODELET / 'scripts' / 'data'
VOCAB = DATA / 'vocabulary'
GOT_FILE = MODELET / 'GoT.ttl'
WIKI_FILE = VOCAB / 'osm_wiki.json'          # snapshot frozen by fetch_osm_wiki.py
WIKI_REVISION = 'https://wiki.openstreetmap.org/w/index.php?oldid='
VOCABULARY = URIRef('https://w3id.org/piirrite/vocabulary')
CC_BY_SA = URIRef('https://creativecommons.org/licenses/by-sa/4.0/')

DATATYPES = {'boolean', 'integer', 'decimal', 'enum', 'text', 'date'}
UNKNOWN = {'?', 'unknown', ''}


def ascii_fold(s: str) -> str:
    s = unicodedata.normalize('NFKD', s)
    return ''.join(c for c in s if not unicodedata.combining(c))


def camel(s: str) -> str:
    words = re.split(r'[^A-Za-z0-9]+', ascii_fold(s))
    return ''.join(w[:1].upper() + w[1:] for w in words if w)


def natural(s: str) -> str:
    return re.sub(r'[_:]+', ' ', s).strip()


def old_local(s: str) -> str:
    """Local name produced by the former creation.py (for the mapping table)."""
    s = ascii_fold(s.replace('-', '_'))
    s = re.sub(r'[^A-Za-z0-9_]+', '_', s)
    s = re.sub(r'_+', '_', s).strip('_')
    return ''.join(w.title() for w in s.split('_'))


def read_csv(name: str) -> list[dict[str, str]]:
    with open(VOCAB / name, encoding='utf-8', newline='') as f:
        return [{k: (v or '').strip() for k, v in row.items()} for row in csv.DictReader(f)]


def campus_tags() -> dict[str, Counter]:
    """All the OSM keys of the campus and their values (with their number of uses)."""
    print('Reading the OSM tags of the campus…')
    g = Graph()
    g.parse(DATA / 'osm.ttl', format='turtle')
    tags: dict[str, Counter] = defaultdict(Counter)
    for _, p, o in g:
        if str(p).startswith(OSM_KEY):
            tags[str(p)[len(OSM_KEY):]][str(o)] += 1
    return tags


class Vocabulary:
    def __init__(self) -> None:
        self.g = Graph()
        for prefix, ns in (('pcv', pcv), ('saref', saref), ('skos', SKOS), ('piirrite', piirrite), ('qudt', qudt),
                           ('unit', unit), ('dcterms', DCTERMS), ('rdfs', RDFS)):
            self.g.bind(prefix, ns)
        self.g.bind('prov', PROV)
        self.owner: dict[str, str] = {}          # name -> what bears it (to detect collisions)
        self.collisions: list[str] = []
        self.report: list[str] = []
        self.wiki_meta = json.loads(WIKI_FILE.read_text(encoding='utf-8')) if WIKI_FILE.exists() else {'pages': {}}
        self.wiki = {t: p for t, p in self.wiki_meta['pages'].items() if p.get('description')}
        self.used = Counter()

    def definitions(self, s: URIRef, mine_fr: str, mine_en: str, title_en: str = '') -> None:
        """Definition from the OSM wiki if there is one (attributed to its revision), otherwise ours; when the wiki
        provides one, our text (details specific to PIIRRITE) becomes a scope note."""
        for lang, mine, title in (('en', mine_en, title_en), ('fr', mine_fr, f'FR:{title_en}' if title_en else '')):
            page = self.wiki.get(title) if title else None
            if page:
                self.g.add((s, SKOS.definition, Literal(page['description'], lang=lang)))
                self.g.add((s, PROV.wasDerivedFrom, URIRef(f"{WIKI_REVISION}{page['revid']}")))
                self.used[f'wiki {lang}'] += 1
                if mine:
                    self.g.add((s, SKOS.scopeNote, Literal(mine, lang=lang)))
            elif mine:
                self.g.add((s, SKOS.definition, Literal(mine, lang=lang)))
                self.used[f'PIIRRITE {lang}'] += 1

    def header(self) -> None:
        h = VOCABULARY
        self.g.add((h, RDF.type, URIRef('http://www.w3.org/ns/dcat#Dataset')))
        self.g.add((h, DCTERMS.title, Literal('Vocabulaire contextuel PIIRRITE (GoT)', lang='fr')))
        self.g.add((h, DCTERMS.title, Literal('PIIRRITE contextual vocabulary (GoT)', lang='en')))
        self.g.add((h, DCTERMS.description, Literal(
            "Glossaire SKOS des propriétés contextuelles, de leurs valeurs admises et des types d'entité de "
            "l'environnement, construit à partir des données du campus et du wiki OpenStreetMap.", lang='fr')))
        self.g.add((h, DCTERMS.description, Literal(
            'SKOS glossary of the contextual properties, their allowed values and the feature kinds of the '
            'environment, built from the campus data and the OpenStreetMap wiki.', lang='en')))
        self.g.add((h, DCTERMS.license, CC_BY_SA))
        self.g.add((h, DCTERMS.source, URIRef('https://wiki.openstreetmap.org')))
        self.g.add((h, DCTERMS.rights, Literal(
            "Les définitions issues du wiki OpenStreetMap sont © contributeurs du wiki OpenStreetMap, sous licence "
            "CC BY-SA 2.0, adaptées (balisage wiki retiré) et rediffusées sous CC BY-SA 4.0 ; chaque concept renvoie "
            f"à la révision exacte de la page utilisée (instantané du {self.wiki_meta.get('retrieved_at', '?')}).",
            lang='fr')))
        self.g.add((h, DCTERMS.rights, Literal(
            "Definitions taken from the OpenStreetMap wiki are © OpenStreetMap wiki contributors, licensed under "
            "CC BY-SA 2.0, adapted (wiki markup removed) and redistributed under CC BY-SA 4.0; each concept links to "
            f"the exact revision of the page used (snapshot of {self.wiki_meta.get('retrieved_at', '?')}).",
            lang='en')))

    def claim(self, name: str, what: str) -> URIRef:
        if name in self.owner and self.owner[name] != what:
            self.collisions.append(f'{name}: {self.owner[name]}  /  {what}')
        self.owner.setdefault(name, what)
        return pcv[name]

    def labels(self, s: URIRef, fr: str, en: str, def_fr: str = '', def_en: str = '') -> None:
        if fr:
            self.g.add((s, SKOS.prefLabel, Literal(fr, lang='fr')))
        if en:
            self.g.add((s, SKOS.prefLabel, Literal(en, lang='en')))
        if def_fr:
            self.g.add((s, SKOS.definition, Literal(def_fr, lang='fr')))
        if def_en:
            self.g.add((s, SKOS.definition, Literal(def_en, lang='en')))

    def scheme(self, name: str, fr: str, en: str) -> URIRef:
        s = self.claim(name, 'scheme')
        self.g.add((s, RDF.type, SKOS.ConceptScheme))
        self.labels(s, fr, en)
        return s


def build(tags: dict[str, Counter]) -> tuple[Vocabulary, dict]:
    v = Vocabulary()
    props_scheme = v.scheme('Properties', 'Propriétés contextuelles', 'Contextual properties')
    kinds_scheme = v.scheme('FeatureKinds', "Types d'entité", 'Feature kinds')
    values_scheme = v.scheme('PropertyValues', 'Valeurs admises', 'Allowed values')
    names: dict = {'property': {}, 'kind': {}, 'value': {}}

    # 1. Entity kinds (kinds.csv); several tags may share the same kind
    kind_rows = read_csv('kinds.csv')
    classifying = {r['tag'].split('=', 1)[0] for r in kind_rows if '=' in r['tag']}
    kinds: dict[str, URIRef] = {}
    by_name: dict[str, list[dict]] = defaultdict(list)
    for r in kind_rows:
        by_name[r['name']].append(r)
    for name, rows in by_name.items():
        k = v.claim(name, 'kind ' + ' + '.join(r['tag'] for r in rows))
        v.g.add((k, RDF.type, saref.FeatureKind))
        v.g.add((k, RDF.type, SKOS.Concept))
        v.g.add((k, SKOS.inScheme, kinds_scheme))
        v.labels(k, rows[0]['label_fr'], rows[0]['label_en'])
        if '=' in rows[0]['tag']:
            v.definitions(k, '', '', f"Tag:{rows[0]['tag']}")
        for r in rows:
            v.g.add((k, SKOS.notation, Literal(r['tag'])))
            kinds[r['tag']] = k
            names['kind'][r['tag']] = name
            if '=' in r['tag']:
                v.g.add((k, DCTERMS.source, URIRef(OSM_TAG + r['tag'])))
            if r['broader']:
                v.g.add((k, SKOS.broader, pcv[r['broader']]))
    for name, rows in by_name.items():
        if len(rows) > 1:
            v.report.append(f"merged kind: {name} <- {', '.join(r['tag'] for r in rows)}")

    # 2. Properties: curated records + all the other keys of the campus (uncurated)
    rows = read_csv('properties.csv')
    curated = {(r['source'], r['key']): r for r in rows}
    for key in sorted(tags):
        if ('osm', key) not in curated:
            curated[('osm', key)] = {'source': 'osm', 'key': key, 'name': '', 'datatype': 'text', 'unit': '',
                                     'separator': '', 'label_fr': '', 'label_en': natural(key),
                                     'definition_fr': '', 'definition_en': '', 'uncurated': '1'}
    properties: dict[tuple[str, str], URIRef] = {}
    for (source, key), r in sorted(curated.items()):
        if r['datatype'] not in DATATYPES:
            sys.exit(f'unknown datatype for {source}:{key}: {r["datatype"]!r}')
        name = r['name'] or camel(key)
        p = v.claim(name, f'property {source}:{key}')
        properties[(source, key)] = p
        names['property'][(source, key)] = name
        v.g.add((p, RDF.type, saref.Property))
        v.g.add((p, RDF.type, SKOS.Concept))
        v.g.add((p, SKOS.inScheme, props_scheme))
        v.g.add((p, SKOS.notation, Literal(key)))
        v.labels(p, r['label_fr'], r['label_en'])
        v.definitions(p, r['definition_fr'], r['definition_en'], f'Key:{key}' if source == 'osm' else '')
        v.g.add((p, DCTERMS.source, URIRef(OSM_WIKI_KEY + key) if source == 'osm'
                 else URIRef(DATASET + DATASET_OF.get(source, source))))
        if r['unit']:
            v.g.add((p, qudt.applicableUnit, unit[r['unit']]))
        if r.get('uncurated'):
            v.g.add((p, SKOS.editorialNote, Literal('Propriété non curée : valeur conservée en texte.', lang='fr')))
            v.g.add((p, SKOS.editorialNote, Literal('Uncurated property: value kept as text.', lang='en')))
        if r['name'] and r['name'] != camel(key):
            v.report.append(f'imposed name: {source}:{key} -> {r["name"]}')
        # the entity kinds drawn from this key are also its allowed values
        if source == 'osm' and key in classifying:
            for tag, k in kinds.items():
                if tag.split('=', 1)[0] == key:
                    v.g.add((p, piirrite.hasAllowedValue, k))

    # 3. Allowed values of the other enumerations
    by_key: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for (source, key) in curated:
        by_key[key].append((source, key))
    enum_values: dict[tuple[str, str], set[str]] = defaultdict(set)
    for r in read_csv('values.csv'):
        owners = by_key.get(r['key'], [])
        if len(owners) != 1:
            sys.exit(f"values.csv: key {r['key']!r} not found or ambiguous ({owners})")
        owner = owners[0]
        name = f"{names['property'][owner]}{camel(r['value'])}"
        val = v.claim(name, f"value {owner[1]}={r['value']}")
        v.g.add((val, RDF.type, SKOS.Concept))
        v.g.add((val, SKOS.inScheme, values_scheme))
        v.g.add((val, SKOS.notation, Literal(r['value'])))
        v.labels(val, r['label_fr'], r['label_en'])
        if owner[0] == 'osm':
            v.definitions(val, '', '', f"Tag:{owner[1]}={r['value']}")
            v.g.add((val, DCTERMS.source, URIRef(f"{OSM_TAG}{owner[1]}={r['value']}")))
        v.g.add((properties[owner], piirrite.hasAllowedValue, val))
        enum_values[owner].add(r['value'])
        names['value'][(owner, r['value'])] = name

    # 4. Checks: campus values outside enumerations, unknown values
    for (source, key), r in sorted(curated.items()):
        if source != 'osm' or key not in tags:
            continue
        allowed = enum_values[(source, key)] | {t.split('=', 1)[1] for t in kinds if t.split('=', 1)[0] == key}
        sep = r['separator']
        seen = Counter()
        for value, n in tags[key].items():
            for part in (value.split(sep) if sep else [value]):
                seen[part.strip()] += n
        unknown = sum(n for x, n in seen.items() if x in UNKNOWN)
        if unknown:
            v.report.append(f'unknown value ("?"): {key} x{unknown}')
        if r['datatype'] == 'enum':
            outside = {x: n for x, n in seen.items() if x not in allowed and x not in UNKNOWN}
            if outside:
                v.report.append(f'outside enumeration: {key}: {dict(sorted(outside.items(), key=lambda i: -i[1]))}')
        if r['datatype'] == 'boolean':
            outside = {x: n for x, n in seen.items() if x not in {'yes', 'no'} | UNKNOWN}
            if outside:
                v.report.append(f'non-conforming boolean: {key}: {outside}')
        if r['datatype'] in ('integer', 'decimal'):
            bad = {x: n for x, n in seen.items() if x not in UNKNOWN and not re.fullmatch(r'-?\d+(\.\d+)?', x)}
            if bad:
                v.report.append(f'unreadable number: {key}: {bad}')
    for tag in sorted(f'{k}={x}' for k in classifying for x in tags.get(k, {})):
        if tag not in kinds and tag.split('=', 1)[1] not in {'no'} | UNKNOWN:
            v.report.append(f'classifying tag without an entity kind: {tag}')
    n_uncurated = sum(1 for r in curated.values() if r.get('uncurated'))
    v.header()
    v.report.insert(0, f'{len(curated)} properties ({len(curated) - n_uncurated} curated, {n_uncurated} uncurated), '
                       f'{len(by_name)} entity kinds, {len(names["value"])} allowed values; definitions: '
                       + ', '.join(f'{k} {n}' for k, n in sorted(v.used.items())))
    return v, names


def mapping(old_file: Path, names: dict) -> list[tuple[str, str, str]]:
    old = Graph()
    old.parse(old_file, format='turtle')
    old_names = {str(s)[len(str(pcv)):] for s in old.subjects() if str(s).startswith(str(pcv))}
    rows = []
    for (source, key), name in sorted(names['property'].items()):
        for cand in (f'P_{old_local(key)}', f'S_{old_local(key)}', f'P_{key}'):
            if cand in old_names:
                rows.append((cand, name, f'property {source}:{key}'))
    for tag, name in sorted(names['kind'].items()):
        value = tag.split('=', 1)[-1]
        for cand in (f'K_{old_local(value)}', f'K_{value}'):
            if cand in old_names:
                rows.append((cand, name, f'kind {tag}'))
    return sorted(set(rows))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--mapping', type=Path, help='former GoT.ttl, to write the mapping table')
    args = parser.parse_args()

    v, names = build(campus_tags())
    if v.collisions:
        print('Name collisions, to be resolved in the CSV files:')
        for c in sorted(set(v.collisions)):
            print('  ', c)
        sys.exit(1)

    if args.mapping:
        rows = mapping(args.mapping, names)
        with open(VOCAB / 'mapping.csv', 'w', encoding='utf-8', newline='') as f:
            w = csv.writer(f)
            w.writerow(['old', 'new', 'origin'])
            w.writerows(rows)
        print(f'{len(rows)} mappings written.')

    v.g.serialize(GOT_FILE, format='turtle')
    (VOCAB / 'report.txt').write_text('\n'.join(v.report) + '\n', encoding='utf-8')
    print(v.report[0])
    print(f'{len(v.g)} triples written to GoT.ttl; report: scripts/data/vocabulary/report.txt')


if __name__ == '__main__':
    main()
