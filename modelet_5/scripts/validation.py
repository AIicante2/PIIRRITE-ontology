"""Validates the ABox of modelet 5 and answers the competency questions.

  1. no blank node;
  2. test sets of the PIIRRITE shapes (`shapes/tests/`): the shapes accept what conforms and catch each faulty
     case, and nothing else;
  3. SHACL on the assembled ABox (`ABox.ttl`, without the template profiles) with three sets of shapes:
       shapes/piirrite.ttl  the TBox read under a closed world (nothing more than what it states);
       shapes/abox.ttl      the production rules of this ABox (IRIs, labels, provenance, time, navigation);
       shapes/values.ttl    datatype, enumeration and unit of each property, generated here from the records of the
                            vocabulary (`scripts/data/vocabulary/properties.csv`) and the GoT;
  4. competency questions (`queries/*.rq`), run with pyoxigraph on `ABox.trig` (named graphs, FROM clauses kept as
     for Fuseki); the queries on profiles are also run on the test set `conditions-ok.ttl` (without FROM). The
     GeoSPARQL functions (`geof:distance`, `geof:relate`, `geof:sfIntersects`, etc.) are provided here (shapely,
     distances in Lambert-93). rdflib is no longer used for queries: on 465,000 triples, its ordering of patterns (it
     starts from "?x a piirrite:AreaOfInterest") made some queries endless;
  5. extended competency questions (`queries/xcq/XCQ_*.rq`, described in `Competency Questions/XCQs.md`): each query
     carries its expected answer (`# expected: …`) and gets a verdict; store = ABox, vocabulary and the test set
     `queries/xcq/fixtures/rules-profiles.trig` (graph/rules, graph/profiles: local store only);
  6. figures, compared with an audit of the first ABox (2026-11-10).

Report: ABox/reports/validation.txt

Usage, from the root of the repository:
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

#: value type of a vocabulary record → XSD datatype of the literal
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


# ------------------------------------------------------------------------------------------------ generated shapes

# Extra allowed forms, mirroring the special cases of sources/osm_tags.py (TagTranslator.convert)
EXTRA_FORMS: dict[str, list[tuple[URIRef, str | None]]] = {'incline': [(XSD.decimal, 'PERCENT')]}


def value_shapes(got: Graph, report: Report) -> Graph:
    """One shape per property of the vocabulary: datatype of the literal, allowed values (enumeration), QUDT unit."""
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
    g.add((prefixes, RDFS.label, Literal('Generated shapes: datatype, enumeration and unit of each property', lang='en')))
    g.add((prefixes, DCTERMS.source, Literal('scripts/data/vocabulary/properties.csv, GoT.ttl')))
    declaration = BNode()
    g.add((prefixes, SH.declare, declaration))
    g.add((declaration, SH.prefix, Literal('saref')))
    g.add((declaration, SH.namespace, Literal(str(saref), datatype=XSD.anyURI)))

    missing, kinds = [], Counter()
    for row in read_csv('properties.csv'):
        candidates = [pcv[row['name']]] if row['name'] else by_notation.get(row['key'], [])
        if len(candidates) != 1:
            missing.append(f"{row['source']}:{row['key']} ({len(candidates)} GoT propert(y/ies))")
            continue
        prop = candidates[0]
        kinds[row['datatype']] += 1
        local = str(prop).split('#')[-1]
        shape = shv[local]
        g.add((shape, RDF.type, SH.NodeShape))
        g.add((shape, RDFS.label, Literal(f'Valeurs de {local}', lang='fr')))
        g.add((shape, RDFS.label, Literal(f'Values of {local}', lang='en')))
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
                for x in (v if isinstance(v, list) else [v]):   # several messages: one per language
                    g.add((ps, SH[k], x))

        # Allowed forms of a value: that of the record (datatype + unit), or the string without a unit that ingestion
        # keeps for a non-conforming value ("default" for Maxheight); the OSM incline mixes both ("up", "10 %").
        datatype = DATATYPES[row['datatype']]
        # a "text" record with a unit (the incline: "up" or "10 %"): the unit only applies to the numeric form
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
            g.add((shape, SH.message, Literal(f'Value of {local} neither typed according to its record (with its '
                                              f'unit) nor a string without a unit', lang='en')))
        if datatype != XSD.string:
            constraint(path=saref.hasValue, datatype=datatype, severity=SH.Warning,
                       message=[Literal(f'Valeur de {local} non conforme à sa fiche, gardée en chaîne', lang='fr'),
                                Literal(f'Value of {local} not conforming to its record, kept as a string', lang='en')])
        if row['datatype'] == 'enum':
            # notation of the concepts = "key=value" (highway=footway); the value carried by hasValue = "footway"
            allowed = sorted({str(n).split('=', 1)[-1] for c in got.objects(prop, piirrite.hasAllowedValue)
                              for n in got.objects(c, SKOS.notation)})
            if allowed:
                values = BNode()
                Collection(g, values, [Literal(v) for v in allowed])
                constraint(path=saref.hasValue, **{'in': values}, severity=SH.Warning,
                           message=[Literal(f'Valeur hors de l’énumération de {local}', lang='fr'),
                                    Literal(f'Value outside the enumeration of {local}', lang='en')])
    report(f'Generated value shapes: {sum(kinds.values())} properties ({dict(kinds)}) -> '
           f'{VALUE_SHAPES.relative_to(MODELET)}')
    if missing:
        report(f'  records without a single property in the GoT: {", ".join(missing)}')
    return g


# ------------------------------------------------------------------------------------------------ SHACL

def english_message(results: Graph, result) -> str:
    """The message of a validation result: the English one when the shape gives one per language."""
    messages = sorted(results.objects(result, SH.resultMessage),
                      key=lambda m: (getattr(m, 'language', None) != 'en', str(m)))
    return str(messages[0]) if messages else ''


def summarise(results: Graph, shapes: Graph, data: Graph, report: Report, examples: int = 3) -> Counter:
    """Groups the results by (severity, shape, path, message) with a few examples."""
    parent = {ps: ns for ns, ps in shapes.subject_objects(SH.property)}
    groups: dict[tuple, list] = defaultdict(list)
    for r in top_results(results):
        source = results.value(r, SH.sourceShape)
        node_shape = parent.get(source, source)
        key = (short(results.value(r, SH.resultSeverity), shapes), short(node_shape, shapes),
               short(results.value(r, SH.resultPath), data) if results.value(r, SH.resultPath) else '',
               IRI_IN_MESSAGE.sub('<…>', english_message(results, r))[:110])
        groups[key].append((results.value(r, SH.focusNode), results.value(r, SH.value)))
    severities = Counter()
    for key in sorted(groups, key=lambda k: (k[0], -len(groups[k]))):
        found = groups[key]
        severities[key[0]] += len(found)
        report(f'  {len(found):6}  {key[0]:11} {key[1]:28} {key[2]:28} {key[3]}')
        for focus, value in found[:examples]:
            report(f'            ex. {short(focus, data)}' + (f'  value {short(value, data)!s}' if value is not None else ''))
    return severities


def run_shacl(data: Graph, shapes: Graph, ontology: Graph):
    """pySHACL only takes from `ont_graph` the schema and the declared OWL individuals (operators): what must be seen
    as data (the GoT, whose properties are typed saref:Property) goes into `data`."""
    conforms, results, _ = pyshacl.validate(
        data, shacl_graph=shapes, ont_graph=ontology, inference='none', advanced=True,
        allow_warnings=True, abort_on_first=False, meta_shacl=False, js=False, debug=False)
    return conforms, results


def top_results(results: Graph) -> list:
    """The top-level validation results: pySHACL (advanced mode) also reports, as `sh:detail`, the nested violation of
    a `sh:node`, attached to the nested node; it is not one more violation."""
    details = set(results.objects(None, SH.detail))
    return [r for r in results.subjects(RDF.type, SH.ValidationResult) if r not in details]


def shape_tests(core: Graph, tbox: Graph, got: Graph, report: Report) -> bool:
    """The test sets, completed with the GoT (the target properties are typed saref:Property there)."""
    report.title('Test sets of the PIIRRITE shapes (shapes/tests)')
    ok = Graph().parse(SHAPES / 'tests' / 'conditions-ok.ttl')
    conforms, results = run_shacl(ok + got, core, tbox)
    flagged = {results.value(r, SH.focusNode) for r in top_results(results)}
    report(f'  conditions-ok.ttl: {"conforms" if conforms else "DOES NOT CONFORM"} '
           f'({len(flagged)} node(s) flagged, 0 expected)')
    for node in sorted(flagged, key=str):
        report(f'      unexpected: {short(node)}')

    ko = Graph().parse(SHAPES / 'tests' / 'conditions-ko.ttl')
    expected = set(ko.subjects(test.expected, Literal(True)))
    _, results = run_shacl(ko + got, core, tbox)
    flagged_ko = {results.value(r, SH.focusNode) for r in top_results(results)}
    caught, missed, extra = expected & flagged_ko, expected - flagged_ko, flagged_ko - expected
    report(f'  conditions-ko.ttl: {len(caught)}/{len(expected)} faulty cases caught, '
           f'{len(missed)} missed, {len(extra)} false alarm(s)')
    for node in sorted(missed, key=str):
        report(f'      missed: {short(node)} — {ko.value(node, RDFS.comment)}')
    for node in sorted(extra, key=str):
        report(f'      false alarm: {short(node)}')
    return conforms and not flagged and not missed and not extra


# ------------------------------------------------------------------------------------------------ queries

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
        return None  # SPARQL error: unsupported unit
    return ox.Literal(repr(projected(a.value).distance(projected(b.value))), datatype=OX_DOUBLE)


def geof_sf_intersects(a: ox.Literal, b: ox.Literal) -> ox.Literal:
    return ox.Literal('true' if projected(a.value).intersects(projected(b.value)) else 'false', datatype=OX_BOOLEAN)


def geof_sf_within(a: ox.Literal, b: ox.Literal) -> ox.Literal:
    return ox.Literal('true' if projected(a.value).within(projected(b.value)) else 'false', datatype=OX_BOOLEAN)


def geof_length(a: ox.Literal, units: ox.NamedNode) -> ox.Literal | None:
    """GeoSPARQL 1.1: length of a line (perimeter of a polygon), in metres (Lambert-93)."""
    if units.value != METRE:
        return None
    return ox.Literal(repr(projected(a.value).length), datatype=OX_DOUBLE)


def geof_relate(a: ox.Literal, b: ox.Literal, matrix: ox.Literal) -> ox.Literal:
    """GeoSPARQL: do the geometries match the given DE-9IM matrix (e.g. T********: intersecting interiors)?"""
    return ox.Literal('true' if projected(a.value).relate_pattern(projected(b.value), matrix.value) else 'false',
                      datatype=OX_BOOLEAN)


GEOF_FUNCTIONS = {ox.NamedNode(GEOF + 'distance'): geof_distance,
                  ox.NamedNode(GEOF + 'relate'): geof_relate,
                  ox.NamedNode(GEOF + 'sfIntersects'): geof_sf_intersects,
                  ox.NamedNode(GEOF + 'sfWithin'): geof_sf_within,
                  ox.NamedNode(GEOF + 'length'): geof_length}

IRI_IN_MESSAGE = re.compile(r'<[^>]+>')  # default messages of pySHACL: the node appears in them
FROM_CLAUSE = re.compile(r'^\s*FROM\s+<[^>]+>\s*$', re.MULTILINE)


def load_store(*sources: tuple[Path, ox.RdfFormat]) -> ox.Store:
    store = ox.Store()  # in memory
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
    report.title('Competency questions (queries/*.rq)')
    for path in sorted(QUERIES.glob('*.rq')):
        text = path.read_text(encoding='utf-8')
        question = next((l[2:] for l in text.splitlines() if l.startswith('# ')), path.stem)
        about_profiles = 'graph/rules' in text or 'graph/profiles' in text
        runs = [('ABox', abox, text)]
        if about_profiles:
            runs.append(('conditions-ok test set', fixtures, FROM_CLAUSE.sub('', text)))
        report('')
        report(f'{path.stem} — {question}')
        for name, store, query in runs:
            start = clock.perf_counter()
            result = store.query(query, custom_functions=GEOF_FUNCTIONS)
            if isinstance(result, ox.QueryBoolean):
                report(f'   [{name}] answer: {"yes" if bool(result) else "no"} '
                       f'({clock.perf_counter() - start:.2f} s)')
                continue
            names = [v.value for v in result.variables]
            found = list(result)
            report(f'   [{name}] {len(found)} row(s) ({clock.perf_counter() - start:.2f} s)')
            for row in found[:rows]:
                report('      ' + ' | '.join(f'{n}={show(row[n], data)}' for n in names))


# ------------------------------------------------------------------------------------------------ XCQ

XCQ = QUERIES / 'xcq'
VOCABULARY_GRAPH = ox.NamedNode('https://w3id.org/piirrite/vocabulary')
EXPECTED = re.compile(r'^#\s*expected\s*:\s*(.+?)\s*$', re.MULTILINE)
ROWS_RULE = re.compile(r'^rows\s*(=|>=|<=)\s*(\d+)$')
ASK_RULE = re.compile(r'^ask\s*=\s*(true|false)$')
VALUE_RULE = re.compile(r'^\?(\w+)\s*(=|!=|>=|<=)\s*(.+)$')
COMPARE = {'=': lambda a, b: a == b, '!=': lambda a, b: a != b, '>=': lambda a, b: a >= b, '<=': lambda a, b: a <= b}


def comparable(term) -> object:
    """Value of an oxigraph term or of an expected value written in the query, for comparison."""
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
    """"pass", "fail" or "informative", with the rules not met. A rule "?var OP value" applies to every row;
    "rows OP n" to their number; "ask = true|false" to an ASK query."""
    if rules == ['informative']:
        return 'informative', []
    broken = []
    for rule in rules:
        if m := ROWS_RULE.match(rule):
            if answer is not None or not COMPARE[m[1]](len(rows), int(m[2])):
                broken.append(f'{rule} (got: {len(rows) if answer is None else "ASK"})')
        elif m := ASK_RULE.match(rule):
            if answer is None or answer != (m[1] == 'true'):
                broken.append(f'{rule} (got: {answer})')
        elif m := VALUE_RULE.match(rule):
            expected = comparable(m[3])
            got = [comparable(row[m[1]]) if m[1] in names else None for row in rows]
            bad = [g for g in got if g is None or not COMPARE[m[2]](g, expected)]
            if not rows or bad:
                broken.append(f'{rule} (got: {", ".join(str(g) for g in (bad or got)[:3]) or "no row"})')
        else:
            broken.append(f'unreadable rule: {rule}')
    return ('pass' if not broken else 'fail'), broken


def xcq_store() -> ox.Store:
    """ABox (named graphs), vocabulary in its graph, and the test set of shared Conditions and profiles
    (graph/rules, graph/profiles: local store only, never Fuseki)."""
    store = load_store((MODELET / 'ABox.trig', ox.RdfFormat.TRIG),
                       (XCQ / 'fixtures' / 'rules-profiles.trig', ox.RdfFormat.TRIG))
    store.bulk_load(path=str(MODELET / 'GoT.ttl'), format=ox.RdfFormat.TURTLE, to_graph=VOCABULARY_GRAPH)
    return store


def run_xcq(store: ox.Store, data: Graph, report: Report, rows: int = 3) -> Counter:
    report.title('Extended competency questions (queries/xcq/XCQ_*.rq)')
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
        size = f'ASK {"true" if answer else "false"}' if answer is not None else f'{len(found)} row(s)'
        report('')
        report(f'{outcome.upper():10} {question}')
        report(f'           {size} ({elapsed:.2f} s); expected: {"; ".join(rules) or "—"}')
        for b in broken:
            report(f'           NOT MET: {b}')
        for row in found[:rows]:
            report('              ' + ' | '.join(f'{n}={show(row[n], data)}' for n in names))
    report('')
    report(f'  summary: {dict(verdicts)}')
    return verdicts


# ------------------------------------------------------------------------------------------------ indicators

def indicators(data: Graph, got: Graph, blank: int, report: Report) -> None:
    report.title('Indicators, compared with the audit of the first ABox (2026-11-10)')
    entities = {e for c in (piirrite.PointOfInterest, piirrite.PolylineOfInterest, piirrite.AreaOfInterest)
                for e in data.subjects(RDF.type, c)}
    pvs = set(data.subjects(RDF.type, saref.PropertyValue))
    allowed = defaultdict(set)
    for p, c in got.subject_objects(piirrite.hasAllowedValue):
        allowed[p].update(str(n).split('=', 1)[-1] for n in got.objects(c, SKOS.notation))  # notation "key=value"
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
    # a proper name (label without a language), or else an FR label and an EN label (shape sha:Entity)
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

    line('Indicator', 'Audit (before)', 'Now')
    line('Environment entities', '—', f'{len(entities)}')
    line('Blank nodes', 'many (values, geometries)', f'{blank}')
    line('Named entities', '0 name kept out of 1,216', f'{len(names)} entities with a Name')
    line('Labels: proper name, or FR and EN', '0 rdfs:label', f'{labelled}/{len(entities)} entities')
    line('Provenance', 'none', f'{sourced}/{len(entities)} entities')
    line('Property values', '20,635', f'{len(values)}')
    line('Empty values', '4,138', f'{empty}')
    line('Literals of the datatype of their record', '792/20,635 typed', f'{typed_ok}/{len(typed)}')
    line('Allowed enumeration values', '0/20,635 linked to a concept',
         f'{enum_ok}/{len(enum_values)} in the enumeration')
    line('Levels', 'strings "0;1;2"', f'{len(level_values)} decimal Level values')
    line('OSM multipolygons', '33 lost (44 relations)',
         f'{len(set(data.subjects(RDF.type, sf.MultiPolygon)))} MultiPolygon geometries')
    line('Navigation graph', 'none', f'{len(edges)} edges, '
         f'{sum(1 for _ in data.triples((None, geo.sfTouches, None)))} geo:sfTouches')
    line('passesBy', '11,790, no level filter', f'{sum(1 for _ in data.triples((None, piirrite.passesBy, None)))}'
         ', same level, same side, 5 m')
    line('Timestamped instants', 'xsd:dateTime without time zone',
         f'{sum(1 for s in stamps if s.datatype == XSD.dateTimeStamp)}/{len(stamps)} xsd:dateTimeStamp')
    line('Context zones', '96 weather zones + 12 pollen',
         f'{len(set(data.subjects(saref.hasFeatureKind, pcv.WeatherZone)))} weather + '
         f'{len(set(data.subjects(saref.hasFeatureKind, pcv.PollenZone)))} pollen')


# ------------------------------------------------------------------------------------------------ main

def main() -> None:
    sys.stdout.reconfigure(encoding='utf-8')
    report = Report()
    report('Validation of the ABox of modelet 5')
    start = clock.perf_counter()

    tbox = Graph().parse(MODELET / 'TBox.ttl')
    got = Graph().parse(MODELET / 'GoT.ttl')
    core = Graph().parse(SHAPES / 'piirrite.ttl')
    tests_ok = shape_tests(core, tbox, got, report)

    report.title('Loading')
    data = Graph().parse(MODELET / 'ABox.ttl')
    report(f'  ABox.ttl: {len(data)} triples ({clock.perf_counter() - start:.0f} s)')
    blank = sum(1 for s, _, o in data if isinstance(s, BNode) or isinstance(o, BNode))
    report(f'  triples with a blank node: {blank}')
    if (None, RDF.type, piirrite.UserProfile) in data:
        report('  WARNING: the ABox contains profiles (template profiles should no longer be assembled)')

    report.title('Generated shapes')
    values = value_shapes(got, report)
    values.serialize(VALUE_SHAPES, format='turtle')

    report.title('SHACL on the ABox (piirrite.ttl + abox.ttl + values.ttl)')
    shapes = core + Graph().parse(SHAPES / 'abox.ttl') + values
    t0 = clock.perf_counter()
    with_vocabulary = data + got
    conforms, results = run_shacl(with_vocabulary, shapes, tbox)
    report(f'  conforms: {"yes" if conforms else "no"} ({clock.perf_counter() - t0:.0f} s)')
    severities = summarise(results, shapes, with_vocabulary, report)
    report(f'  total: {dict(severities) or "no result"}')

    abox = load_store((MODELET / 'ABox.trig', ox.RdfFormat.TRIG))
    fixtures = load_store((SHAPES / 'tests' / 'conditions-ok.ttl', ox.RdfFormat.TURTLE),
                          (MODELET / 'TBox.ttl', ox.RdfFormat.TURTLE))
    run_queries(abox, fixtures, data, report)
    xcq_verdicts = run_xcq(xcq_store(), data, report)
    indicators(data, got, blank, report)

    report.title('Summary')
    report(f'  shape test sets: {"passed" if tests_ok else "FAILED"}')
    report(f'  ABox: {"conforms" if conforms else "does not conform"} {dict(severities)}')
    report(f'  XCQ: {dict(xcq_verdicts)}')
    report(f'  total duration: {clock.perf_counter() - start:.0f} s')
    report.write()
    print(f'\nReport written to {REPORT.relative_to(MODELET)}')


if __name__ == '__main__':
    main()
