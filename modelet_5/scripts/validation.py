"""Valide l'ABox du modelet 5 (sous-étape 2.9) et répond aux questions de compétence.

  1. absence de nœud blanc (D4) ;
  2. jeux d'essai des formes de PIIRRITE (`shapes/tests/`) : les formes acceptent ce qui est conforme et repèrent
     chaque cas fautif, et rien d'autre ;
  3. SHACL sur l'ABox assemblée (`ABox.ttl`, sans les profils modèles) avec trois jeux de formes :
       shapes/piirrite.ttl  la TBox lue en monde fermé (rien de plus que ce qu'elle affirme) ;
       shapes/abox.ttl      les règles de production de cette ABox (IRI, libellés, provenance, temps, navigation) ;
       shapes/values.ttl    type, énumération et unité de chaque propriété, générées ici à partir des fiches du
                            vocabulaire (`scripts/data/vocabulary/properties.csv`) et du GoT ;
  4. questions de compétence (`queries/*.rq`), exécutées avec pyoxigraph sur `ABox.trig` (graphes nommés, clauses
     FROM gardées comme pour Fuseki) ; les requêtes sur les profils sont aussi jouées sur le jeu d'essai
     `conditions-ok.ttl` (sans FROM). Les fonctions GeoSPARQL (`geof:distance`, `geof:relate`, `geof:sfIntersects`,
     etc.) sont fournies ici (shapely, distances en Lambert-93). rdflib n'est plus utilisé pour les requêtes : sur 465 000 triplets, son
     ordre des motifs (il part de « ?x a piirrite:AreaOfInterest ») rendait certaines requêtes interminables ;
  5. questions de compétence étendues (`queries/xcq/XCQ_*.rq`, décrites dans `Competency Questions/XCQs.md`) : chaque
     requête porte sa réponse attendue (`# attendu : …`) et reçoit un verdict ; magasin = ABox, vocabulaire et jeu
     d'essai `queries/xcq/fixtures/rules-profiles.trig` (graph/rules, graph/profiles : magasin local seulement) ;
  6. indicateurs chiffrés, comparés à l'audit du 2026-11-10 (`opaline-abox-audit.md`).

Rapport : ABox/reports/validation.txt

Usage, depuis la racine du dépôt :
  python -m modelet_5.scripts.validation
"""
from __future__ import annotations

import re
import sys
import time as clock
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path

import pyoxigraph as ox
import pyshacl
from pyproj import Transformer
from rdflib import BNode, Graph, Literal, Namespace, URIRef
from rdflib.collection import Collection
from rdflib.namespace import DCTERMS, PROV, RDF, RDFS, SH, SKOS, XSD
from shapely import wkt as shapely_wkt
from shapely.ops import transform

from utilities.utilities import get_current_path

from .creation import read_csv
from .sources.base import geo, init_graph, pcv, piirrite, saref, sf, time

MODELET = Path(get_current_path()).parent
SHAPES = MODELET / 'shapes'
QUERIES = MODELET / 'queries'
REPORT = MODELET / 'ABox' / 'reports' / 'validation.txt'
VALUE_SHAPES = SHAPES / 'values.ttl'

shv = Namespace('https://w3id.org/piirrite/shapes/values#')
qudt = Namespace('http://qudt.org/schema/qudt/')
unit = Namespace('http://qudt.org/vocab/unit/')
test = Namespace('http://example.org/piirrite-test#')

#: type de valeur d'une fiche du vocabulaire → type XSD du littéral
DATATYPES = {'decimal': XSD.decimal, 'integer': XSD.integer, 'boolean': XSD.boolean,
             'enum': XSD.string, 'text': XSD.string}


class Report:
    def __init__(self) -> None:
        self.lines: list[str] = []

    def __call__(self, text: str = '') -> None:
        print(text, flush=True)
        self.lines.append(text)

    def title(self, text: str) -> None:
        self('')
        self(f'== {text} ' + '=' * max(0, 100 - len(text)))

    def write(self) -> None:
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        REPORT.write_text('\n'.join(self.lines) + '\n', encoding='utf-8')


def short(node, g: Graph | None = None) -> str:
    if isinstance(node, BNode):
        return '_:…'
    text = str(node)
    if '/data/environment/' in text:
        uuid, _, rest = text.split('/data/environment/')[1].partition('/')
        return f'env:{uuid[:8]}' + (f'/{rest}' if rest else '')
    if g is not None and isinstance(node, URIRef):
        try:
            return g.namespace_manager.normalizeUri(node)
        except Exception:
            pass
    return text if len(text) <= 70 else text[:67] + '…'


# ------------------------------------------------------------------------------------------------ formes générées

# Formes supplémentaires admises, en miroir des cas particuliers de sources/osm_tags.py (Translator.convert)
EXTRA_FORMS: dict[str, list[tuple[URIRef, str | None]]] = {'incline': [(XSD.decimal, 'PERCENT')]}


def value_shapes(got: Graph, report: Report) -> Graph:
    """Une forme par propriété du vocabulaire : type du littéral, valeurs admises (énumération), unité QUDT."""
    by_notation: dict[str, list[URIRef]] = defaultdict(list)
    for p in got.subjects(RDF.type, saref.Property):
        for n in got.objects(p, SKOS.notation):
            by_notation[str(n)].append(p)

    g = init_graph()
    g.bind('sh', SH)
    g.bind('shv', shv)
    g.bind('unit', unit)
    prefixes = shv['']
    g.add((prefixes, RDFS.label, Literal('Formes générées : type, énumération et unité de chaque propriété', lang='fr')))
    g.add((prefixes, DCTERMS.source, Literal('scripts/data/vocabulary/properties.csv, GoT.ttl')))
    declaration = BNode()
    g.add((prefixes, SH.declare, declaration))
    g.add((declaration, SH.prefix, Literal('saref')))
    g.add((declaration, SH.namespace, Literal(str(saref), datatype=XSD.anyURI)))

    missing, kinds = [], Counter()
    for row in read_csv('properties.csv'):
        candidates = [pcv[row['name']]] if row['name'] else by_notation.get(row['key'], [])
        if len(candidates) != 1:
            missing.append(f"{row['source']}:{row['key']} ({len(candidates)} propriété(s) du GoT)")
            continue
        prop = candidates[0]
        kinds[row['datatype']] += 1
        local = str(prop).split('#')[-1]
        shape = shv[local]
        g.add((shape, RDF.type, SH.NodeShape))
        g.add((shape, RDFS.label, Literal(f'Valeurs de {local}', lang='fr')))
        target = BNode()
        g.add((shape, SH.target, target))
        g.add((target, RDF.type, SH.SPARQLTarget))
        g.add((target, SH.prefixes, prefixes))
        g.add((target, SH.select, Literal(f'SELECT ?this WHERE {{ ?this saref:isValueOfProperty <{prop}> }}')))

        def constraint(**kw) -> None:
            ps = BNode()
            g.add((shape, SH.property, ps))
            g.add((ps, SH.path, kw.pop('path')))
            for k, v in kw.items():
                g.add((ps, SH[k], v))

        # Formes admises d'une valeur : celle de la fiche (type + unité), ou la chaîne sans unité que l'ingestion garde
        # pour une valeur non conforme (« default » pour Maxheight) ; la pente OSM mêle les deux (« up », « 10 % »).
        datatype = DATATYPES[row['datatype']]
        # une fiche « texte » à unité (la pente : « up » ou « 10 % ») : l'unité ne vaut que pour la forme numérique
        fiche_unit = (row['unit'] or None) if datatype != XSD.string else None
        forms = [(datatype, fiche_unit)] + EXTRA_FORMS.get(row['key'], [])
        if (XSD.string, None) not in forms:
            forms.append((XSD.string, None))
        alternatives = []
        for dt, unit_name in forms:
            alt = BNode()
            alternatives.append(alt)
            for kw in ({'path': saref.hasValue, 'datatype': dt},
                       {'path': saref.isMeasuredIn, 'minCount': Literal(1), 'maxCount': Literal(1),
                        'hasValue': unit[unit_name]} if unit_name else
                       {'path': saref.isMeasuredIn, 'maxCount': Literal(0)}):
                ps = BNode()
                g.add((alt, SH.property, ps))
                for k, v in kw.items():
                    g.add((ps, SH[k], v))
        if len(alternatives) == 1:
            g.add((shape, SH['and'], Collection(g, BNode(), alternatives).uri))
        else:
            g.add((shape, SH['or'], Collection(g, BNode(), alternatives).uri))
            g.add((shape, SH.message, Literal(f'Valeur de {local} ni typée selon sa fiche (avec son unité), '
                                              f'ni chaîne sans unité', lang='fr')))
        if datatype != XSD.string:
            constraint(path=saref.hasValue, datatype=datatype, severity=SH.Warning,
                       message=Literal(f'Valeur de {local} non conforme à sa fiche, gardée en chaîne', lang='fr'))
        if row['datatype'] == 'enum':
            # notation des concepts = « clé=valeur » (highway=footway) ; la valeur portée par hasValue = « footway »
            allowed = sorted({str(n).split('=', 1)[-1] for c in got.objects(prop, piirrite.hasAllowedValue)
                              for n in got.objects(c, SKOS.notation)})
            if allowed:
                values = BNode()
                Collection(g, values, [Literal(v) for v in allowed])
                constraint(path=saref.hasValue, **{'in': values}, severity=SH.Warning,
                           message=Literal(f'Valeur hors de l’énumération de {local}', lang='fr'))
    report(f'Formes de valeurs générées : {sum(kinds.values())} propriétés ({dict(kinds)}) -> '
           f'{VALUE_SHAPES.relative_to(MODELET)}')
    if missing:
        report(f'  fiches sans propriété unique dans le GoT : {", ".join(missing)}')
    return g


# ------------------------------------------------------------------------------------------------ SHACL

def summarise(results: Graph, shapes: Graph, data: Graph, report: Report, examples: int = 3) -> Counter:
    """Regroupe les résultats par (gravité, forme, chemin, message) avec quelques exemples."""
    parent = {ps: ns for ns, ps in shapes.subject_objects(SH.property)}
    groups: dict[tuple, list] = defaultdict(list)
    for r in top_results(results):
        source = results.value(r, SH.sourceShape)
        node_shape = parent.get(source, source)
        key = (short(results.value(r, SH.resultSeverity), shapes), short(node_shape, shapes),
               short(results.value(r, SH.resultPath), data) if results.value(r, SH.resultPath) else '',
               IRI_IN_MESSAGE.sub('<…>', str(results.value(r, SH.resultMessage) or ''))[:110])
        groups[key].append((results.value(r, SH.focusNode), results.value(r, SH.value)))
    severities = Counter()
    for key in sorted(groups, key=lambda k: (k[0], -len(groups[k]))):
        found = groups[key]
        severities[key[0]] += len(found)
        report(f'  {len(found):6}  {key[0]:11} {key[1]:28} {key[2]:28} {key[3]}')
        for focus, value in found[:examples]:
            report(f'            ex. {short(focus, data)}' + (f'  valeur {short(value, data)!s}' if value is not None else ''))
    return severities


def run_shacl(data: Graph, shapes: Graph, ontology: Graph):
    """pySHACL ne reprend de `ont_graph` que le schéma et les individus OWL déclarés (opérateurs) : ce qui doit être
    vu comme des données (le GoT, dont les propriétés sont typées saref:Property) va dans `data`."""
    conforms, results, _ = pyshacl.validate(
        data, shacl_graph=shapes, ont_graph=ontology, inference='none', advanced=True,
        allow_warnings=True, abort_on_first=False, meta_shacl=False, js=False, debug=False)
    return conforms, results


def top_results(results: Graph) -> list:
    """Les résultats de validation de premier niveau : pySHACL (mode avancé) rapporte aussi, en `sh:detail`, la
    violation imbriquée d'un `sh:node`, attachée au nœud imbriqué ; ce n'est pas une violation de plus."""
    details = set(results.objects(None, SH.detail))
    return [r for r in results.subjects(RDF.type, SH.ValidationResult) if r not in details]


def shape_tests(core: Graph, tbox: Graph, got: Graph, report: Report) -> bool:
    """Les jeux d'essai, complétés par le GoT (les propriétés visées y sont typées saref:Property)."""
    report.title('Jeux d’essai des formes de PIIRRITE (shapes/tests)')
    ok = Graph().parse(SHAPES / 'tests' / 'conditions-ok.ttl')
    conforms, results = run_shacl(ok + got, core, tbox)
    flagged = {results.value(r, SH.focusNode) for r in top_results(results)}
    report(f'  conditions-ok.ttl : {"conforme" if conforms else "NON CONFORME"} '
           f'({len(flagged)} nœud(s) signalé(s), 0 attendu)')
    for node in sorted(flagged, key=str):
        report(f'      inattendu : {short(node)}')

    ko = Graph().parse(SHAPES / 'tests' / 'conditions-ko.ttl')
    expected = set(ko.subjects(test.expected, Literal(True)))
    _, results = run_shacl(ko + got, core, tbox)
    flagged_ko = {results.value(r, SH.focusNode) for r in top_results(results)}
    caught, missed, extra = expected & flagged_ko, expected - flagged_ko, flagged_ko - expected
    report(f'  conditions-ko.ttl : {len(caught)}/{len(expected)} cas fautifs repérés, '
           f'{len(missed)} manqué(s), {len(extra)} fausse(s) alerte(s)')
    for node in sorted(missed, key=str):
        report(f'      manqué : {short(node)} — {ko.value(node, RDFS.comment)}')
    for node in sorted(extra, key=str):
        report(f'      fausse alerte : {short(node)}')
    return conforms and not flagged and not missed and not extra


# ------------------------------------------------------------------------------------------------ requêtes

GEOF = 'http://www.opengis.net/def/function/geosparql/'
METRE = 'http://www.opengis.net/def/uom/OGC/1.0/metre'
TO_LAMBERT93 = Transformer.from_crs('EPSG:4326', 'EPSG:2154', always_xy=True)
OX_DOUBLE = ox.NamedNode(str(XSD.double))
OX_BOOLEAN = ox.NamedNode(str(XSD.boolean))


@lru_cache(maxsize=None)
def projected(lexical: str):
    return transform(TO_LAMBERT93.transform, shapely_wkt.loads(lexical))


def geof_distance(a: ox.Literal, b: ox.Literal, units: ox.NamedNode) -> ox.Literal | None:
    if units.value != METRE:
        return None  # erreur SPARQL : unité non prise en charge
    return ox.Literal(repr(projected(a.value).distance(projected(b.value))), datatype=OX_DOUBLE)


def geof_sf_intersects(a: ox.Literal, b: ox.Literal) -> ox.Literal:
    return ox.Literal('true' if projected(a.value).intersects(projected(b.value)) else 'false', datatype=OX_BOOLEAN)


def geof_sf_within(a: ox.Literal, b: ox.Literal) -> ox.Literal:
    return ox.Literal('true' if projected(a.value).within(projected(b.value)) else 'false', datatype=OX_BOOLEAN)


def geof_length(a: ox.Literal, units: ox.NamedNode) -> ox.Literal | None:
    """GeoSPARQL 1.1 : longueur d'une ligne (périmètre d'un polygone), en mètres (Lambert-93)."""
    if units.value != METRE:
        return None
    return ox.Literal(repr(projected(a.value).length), datatype=OX_DOUBLE)


def geof_relate(a: ox.Literal, b: ox.Literal, matrix: ox.Literal) -> ox.Literal:
    """GeoSPARQL : les géométries vérifient-elles la matrice DE-9IM donnée (ex. T******** : intérieurs sécants) ?"""
    return ox.Literal('true' if projected(a.value).relate_pattern(projected(b.value), matrix.value) else 'false',
                      datatype=OX_BOOLEAN)


GEOF_FUNCTIONS = {ox.NamedNode(GEOF + 'distance'): geof_distance,
                  ox.NamedNode(GEOF + 'relate'): geof_relate,
                  ox.NamedNode(GEOF + 'sfIntersects'): geof_sf_intersects,
                  ox.NamedNode(GEOF + 'sfWithin'): geof_sf_within,
                  ox.NamedNode(GEOF + 'length'): geof_length}

IRI_IN_MESSAGE = re.compile(r'<[^>]+>')  # messages par défaut de pySHACL : le nœud y figure
FROM_CLAUSE = re.compile(r'^\s*FROM\s+<[^>]+>\s*$', re.MULTILINE)


def load_store(*sources: tuple[Path, ox.RdfFormat]) -> ox.Store:
    store = ox.Store()  # en mémoire
    for path, fmt in sources:
        store.bulk_load(path=str(path), format=fmt)
    return store


def show(term, data: Graph) -> str:
    if term is None:
        return '—'
    if isinstance(term, ox.NamedNode):
        return short(URIRef(term.value), data)
    return term.value if isinstance(term, ox.Literal) else str(term)


def run_queries(abox: ox.Store, fixtures: ox.Store, data: Graph, report: Report, rows: int = 5) -> None:
    report.title('Questions de compétence (queries/*.rq)')
    for path in sorted(QUERIES.glob('*.rq')):
        text = path.read_text(encoding='utf-8')
        question = next((l[2:] for l in text.splitlines() if l.startswith('# ')), path.stem)
        about_profiles = 'graph/rules' in text or 'graph/profiles' in text
        runs = [('ABox', abox, text)]
        if about_profiles:
            runs.append(('jeu d’essai conditions-ok', fixtures, FROM_CLAUSE.sub('', text)))
        report('')
        report(f'{path.stem} — {question}')
        for name, store, query in runs:
            start = clock.perf_counter()
            result = store.query(query, custom_functions=GEOF_FUNCTIONS)
            if isinstance(result, ox.QueryBoolean):
                report(f'   [{name}] réponse : {"oui" if bool(result) else "non"} '
                       f'({clock.perf_counter() - start:.2f} s)')
                continue
            names = [v.value for v in result.variables]
            found = list(result)
            report(f'   [{name}] {len(found)} ligne(s) ({clock.perf_counter() - start:.2f} s)')
            for row in found[:rows]:
                report('      ' + ' | '.join(f'{n}={show(row[n], data)}' for n in names))


# ------------------------------------------------------------------------------------------------ XCQ

XCQ = QUERIES / 'xcq'
VOCABULARY_GRAPH = ox.NamedNode('https://w3id.org/piirrite/vocabulary')
EXPECTED = re.compile(r'^#\s*attendu\s*:\s*(.+?)\s*$', re.MULTILINE)
ROWS_RULE = re.compile(r'^lignes\s*(=|>=|<=)\s*(\d+)$')
ASK_RULE = re.compile(r'^ask\s*=\s*(vrai|faux)$')
VALUE_RULE = re.compile(r'^\?(\w+)\s*(=|!=|>=|<=)\s*(.+)$')
COMPARE = {'=': lambda a, b: a == b, '!=': lambda a, b: a != b, '>=': lambda a, b: a >= b, '<=': lambda a, b: a <= b}


def comparable(term) -> object:
    """Valeur d'un terme oxigraph ou d'une valeur attendue écrite dans la requête, pour la comparer."""
    if term is None:
        return None
    text = term.value if isinstance(term, (ox.Literal, ox.NamedNode)) else str(term).strip()
    if text.startswith('<') and text.endswith('>'):
        return text[1:-1]
    if text.startswith('"') and text.endswith('"'):
        return text[1:-1]
    try:
        return float(text)
    except ValueError:
        return text


def verdict(rules: list[str], answer, rows: list, names: list[str]) -> tuple[str, list[str]]:
    """« réussi », « échec » ou « informatif », avec les règles non tenues. Une règle « ?var OP valeur » vaut pour
    toutes les lignes ; « lignes OP n » pour leur nombre ; « ask = vrai|faux » pour une requête ASK."""
    if rules == ['informatif']:
        return 'informatif', []
    broken = []
    for rule in rules:
        if m := ROWS_RULE.match(rule):
            if answer is not None or not COMPARE[m[1]](len(rows), int(m[2])):
                broken.append(f'{rule} (obtenu : {len(rows) if answer is None else "ASK"})')
        elif m := ASK_RULE.match(rule):
            if answer is None or answer != (m[1] == 'vrai'):
                broken.append(f'{rule} (obtenu : {answer})')
        elif m := VALUE_RULE.match(rule):
            expected = comparable(m[3])
            got = [comparable(row[m[1]]) if m[1] in names else None for row in rows]
            bad = [g for g in got if g is None or not COMPARE[m[2]](g, expected)]
            if not rows or bad:
                broken.append(f'{rule} (obtenu : {", ".join(str(g) for g in (bad or got)[:3]) or "aucune ligne"})')
        else:
            broken.append(f'règle illisible : {rule}')
    return ('réussi' if not broken else 'échec'), broken


def xcq_store() -> ox.Store:
    """ABox (graphes nommés), vocabulaire dans son graphe, et le jeu d'essai des Conditions partagées et profils
    (graph/rules, graph/profiles : magasin local seulement, jamais Fuseki)."""
    store = load_store((MODELET / 'ABox.trig', ox.RdfFormat.TRIG),
                       (XCQ / 'fixtures' / 'rules-profiles.trig', ox.RdfFormat.TRIG))
    store.bulk_load(path=str(MODELET / 'GoT.ttl'), format=ox.RdfFormat.TURTLE, to_graph=VOCABULARY_GRAPH)
    return store


def run_xcq(store: ox.Store, data: Graph, report: Report, rows: int = 3) -> Counter:
    report.title('Questions de compétence étendues (queries/xcq/XCQ_*.rq)')
    verdicts = Counter()
    for path in sorted(XCQ.glob('XCQ_*.rq')):
        text = path.read_text(encoding='utf-8')
        question = next((l[2:] for l in text.splitlines() if l.startswith('# ')), path.stem)
        rules = EXPECTED.findall(text)
        start = clock.perf_counter()
        result = store.query(text, custom_functions=GEOF_FUNCTIONS)
        if isinstance(result, ox.QueryBoolean):
            answer, found, names = bool(result), [], []
        else:
            answer, names = None, [v.value for v in result.variables]
            found = list(result)
        elapsed = clock.perf_counter() - start
        outcome, broken = verdict(rules, answer, found, names)
        verdicts[outcome] += 1
        size = f'ASK {"vrai" if answer else "faux"}' if answer is not None else f'{len(found)} ligne(s)'
        report('')
        report(f'{outcome.upper():10} {question}')
        report(f'           {size} ({elapsed:.2f} s) ; attendu : {" ; ".join(rules) or "—"}')
        for b in broken:
            report(f'           NON TENU : {b}')
        for row in found[:rows]:
            report('              ' + ' | '.join(f'{n}={show(row[n], data)}' for n in names))
    report('')
    report(f'  bilan : {dict(verdicts)}')
    return verdicts


# ------------------------------------------------------------------------------------------------ indicateurs

def indicators(data: Graph, got: Graph, blank: int, report: Report) -> None:
    report.title('Indicateurs, comparés à l’audit du 2026-11-10 (opaline-abox-audit.md)')
    entities = {e for c in (piirrite.PointOfInterest, piirrite.PolylineOfInterest, piirrite.AreaOfInterest)
                for e in data.subjects(RDF.type, c)}
    pvs = set(data.subjects(RDF.type, saref.PropertyValue))
    allowed = defaultdict(set)
    for p, c in got.subject_objects(piirrite.hasAllowedValue):
        allowed[p].update(str(n).split('=', 1)[-1] for n in got.objects(c, SKOS.notation))  # notation « clé=valeur »
    datatype_of = {}
    by_notation = {str(n): p for p in got.subjects(RDF.type, saref.Property) for n in got.objects(p, SKOS.notation)}
    for row in read_csv('properties.csv'):
        prop = pcv[row['name']] if row['name'] else by_notation.get(row['key'])
        if prop is not None:
            datatype_of[prop] = DATATYPES[row['datatype']]

    values = [(pv, data.value(pv, saref.isValueOfProperty), data.value(pv, saref.hasValue)) for pv in pvs]
    empty = sum(1 for _, _, v in values if v is None or str(v) == '')
    enum_values = [(p, v) for _, p, v in values if p in allowed and v is not None]
    enum_ok = sum(1 for p, v in enum_values if str(v) in allowed[p])
    typed = [(p, v) for _, p, v in values if p in datatype_of and v is not None]
    typed_ok = sum(1 for p, v in typed if (v.datatype or XSD.string) == datatype_of[p])
    names = {e for e in entities for pv in data.objects(e, saref.hasPropertyValue)
             if data.value(pv, saref.isValueOfProperty) == pcv.Name}
    # un nom propre (libellé sans langue), ou bien un libellé FR et un libellé EN (forme sha:Entity)
    labelled = sum(1 for e in entities
                   if {l.language for l in data.objects(e, RDFS.label)} & {None} or
                   {l.language for l in data.objects(e, RDFS.label)} >= {'fr', 'en'})
    sourced = sum(1 for e in entities
                  if (e, DCTERMS.source, None) in data or (e, PROV.wasDerivedFrom, None) in data)
    edges = set(data.subjects(RDF.type, piirrite.NavigablePath))
    stamps = list(data.objects(None, time.inXSDDateTimeStamp))
    level_values = [v for _, p, v in values if p == pcv.Level and v is not None]

    def line(label: str, before: str, now: str) -> None:
        report(f'  {label:44} {before:34} {now}')

    line('Indicateur', 'Audit (avant)', 'Maintenant')
    line('Entités de l’environnement', '—', f'{len(entities)}')
    line('Nœuds blancs (D4)', 'nombreux (valeurs, géométries)', f'{blank}')
    line('Entités nommées (B5)', '0 nom gardé sur 1 216', f'{len(names)} entités avec un Name')
    line('Libellés : nom propre, ou FR et EN (B6)', '0 rdfs:label', f'{labelled}/{len(entities)} entités')
    line('Provenance (C8)', 'aucune', f'{sourced}/{len(entities)} entités')
    line('Valeurs de propriété', '20 635', f'{len(values)}')
    line('Valeurs vides (B5)', '4 138', f'{empty}')
    line('Littéraux du type de leur fiche (B9, C5)', '792/20 635 typés', f'{typed_ok}/{len(typed)}')
    line('Valeurs d’énumération admises (B3, C6)', '0/20 635 reliées à un concept',
         f'{enum_ok}/{len(enum_values)} dans l’énumération')
    line('Étages (C2)', 'chaînes « 0;1;2 »', f'{len(level_values)} valeurs Level décimales')
    line('Multipolygones OSM (B7)', '33 perdus (44 relations)',
         f'{len(set(data.subjects(RDF.type, sf.MultiPolygon)))} géométries MultiPolygon')
    line('Graphe de navigation (C1, B14)', 'aucun', f'{len(edges)} arêtes, '
         f'{sum(1 for _ in data.triples((None, geo.sfTouches, None)))} geo:sfTouches')
    line('passesBy (B8)', '11 790, sans filtre d’étage', f'{sum(1 for _ in data.triples((None, piirrite.passesBy, None)))}'
         ', même étage, même côté, 5 m')
    line('Instants horodatés (B11)', 'xsd:dateTime sans fuseau',
         f'{sum(1 for s in stamps if s.datatype == XSD.dateTimeStamp)}/{len(stamps)} xsd:dateTimeStamp')
    line('Zones de contexte (C7)', '96 zones météo + 12 pollen',
         f'{len(set(data.subjects(saref.hasFeatureKind, pcv.WeatherZone)))} météo + '
         f'{len(set(data.subjects(saref.hasFeatureKind, pcv.PollenZone)))} pollen')


# ------------------------------------------------------------------------------------------------ main

def main() -> None:
    sys.stdout.reconfigure(encoding='utf-8')
    report = Report()
    report('Validation de l’ABox du modelet 5 (sous-étape 2.9)')
    start = clock.perf_counter()

    tbox = Graph().parse(MODELET / 'TBox.ttl')
    got = Graph().parse(MODELET / 'GoT.ttl')
    core = Graph().parse(SHAPES / 'piirrite.ttl')
    tests_ok = shape_tests(core, tbox, got, report)

    report.title('Chargement')
    data = Graph().parse(MODELET / 'ABox.ttl')
    report(f'  ABox.ttl : {len(data)} triplets ({clock.perf_counter() - start:.0f} s)')
    blank = sum(1 for s, _, o in data if isinstance(s, BNode) or isinstance(o, BNode))
    report(f'  triplets avec un nœud blanc : {blank}')
    if (None, RDF.type, piirrite.UserProfile) in data:
        report('  ATTENTION : l’ABox contient des profils (les profils modèles ne devraient plus être assemblés)')

    report.title('Formes générées')
    values = value_shapes(got, report)
    values.serialize(VALUE_SHAPES, format='turtle')

    report.title('SHACL sur l’ABox (piirrite.ttl + abox.ttl + values.ttl)')
    shapes = core + Graph().parse(SHAPES / 'abox.ttl') + values
    t0 = clock.perf_counter()
    with_vocabulary = data + got
    conforms, results = run_shacl(with_vocabulary, shapes, tbox)
    report(f'  conforme : {"oui" if conforms else "non"} ({clock.perf_counter() - t0:.0f} s)')
    severities = summarise(results, shapes, with_vocabulary, report)
    report(f'  total : {dict(severities) or "aucun résultat"}')

    abox = load_store((MODELET / 'ABox.trig', ox.RdfFormat.TRIG))
    fixtures = load_store((SHAPES / 'tests' / 'conditions-ok.ttl', ox.RdfFormat.TURTLE),
                          (MODELET / 'TBox.ttl', ox.RdfFormat.TURTLE))
    run_queries(abox, fixtures, data, report)
    xcq_verdicts = run_xcq(xcq_store(), data, report)
    indicators(data, got, blank, report)

    report.title('Bilan')
    report(f'  jeux d’essai des formes : {"réussis" if tests_ok else "ÉCHEC"}')
    report(f'  ABox : {"conforme" if conforms else "non conforme"} {dict(severities)}')
    report(f'  XCQ : {dict(xcq_verdicts)}')
    report(f'  durée totale : {clock.perf_counter() - start:.0f} s')
    report.write()
    print(f'\nRapport écrit dans {REPORT.relative_to(MODELET)}')


if __name__ == '__main__':
    main()
