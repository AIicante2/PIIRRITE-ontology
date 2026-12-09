"""OntoClean check of the PIIRRITE classes (phase 2 of the evaluation protocol).

What can be checked automatically, once the meta-properties have been assigned by hand:

  1. completeness and form of the tags: each PIIRRITE class, and each named class that subsumes it, has an allowed
     value for R (+R, -R, ~R), I (+I, -I), U (+U, -U, ~U) and D (+D, -D);
  2. subsumption constraints (Guarino & Welty, "An Overview of OntoClean", Handbook on Ontologies, 2009), for every
     pair q ⊒ p of the transitive closure of the asserted hierarchy:
       C1  q anti-rigid (~R)            ⇒  p anti-rigid (~R)
       C2  q carries identity (+I)      ⇒  p too (+I)
       C3  q carries unity (+U)         ⇒  p too (+U)
       C4  q anti-unity (~U)            ⇒  p too (~U)
       C5  q dependent (+D)             ⇒  p too (+D)
     C2 and C3 only check that a criterion is present, not that it is the same criterion: that remains a judgement;
  3. sortal individuation warning ("no entity without identity"): a -I class no subsuming class of which carries
     identity;
  4. inter-annotator agreement, when several tag files are given: Cohen's κ per meta-property, for each pair of
     annotators, and list of the disagreements.

The hierarchy is the one asserted in the TBox (rdfs:subClassOf between named classes, members of
owl:disjointUnionOf, equivalences between named classes), without a reasoner.

Format of a tag file (CSV, UTF-8): columns class, R, I, U, D, and optionally confidence, justification; the class
is written as a CURIE (piirrite:Requirement, geo:Feature…), with the prefixes of the TBox.

Usage, from the root of the repository:
  python eval/ontoclean/check_ontoclean.py eval/ontoclean/tags-A1.csv [tags-A2.csv …] [--tbox …] [--json report.json]

Exit code: 0 without violation, 1 if a tag file is incomplete or ill-formed, 2 if a constraint is violated.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

from rdflib import OWL, RDF, RDFS, Graph, URIRef
from rdflib.collection import Collection

REPO = Path(__file__).resolve().parents[2]
DEFAULT_TBOX = REPO / 'modelet_5' / 'TBox.ttl'
PIIRRITE = 'https://w3id.org/piirrite/core#'

ALLOWED = {'R': {'+R', '-R', '~R'}, 'I': {'+I', '-I'}, 'U': {'+U', '-U', '~U'}, 'D': {'+D', '-D'}}
META = tuple(ALLOWED)

#: (code, meta-property, value of the subsuming class, values allowed for the subsumed class, statement)
CONSTRAINTS = (
    ('C1', 'R', '~R', {'~R'}, 'an anti-rigid class only subsumes anti-rigid classes'),
    ('C2', 'I', '+I', {'+I'}, 'the identity of a class is carried by the classes it subsumes'),
    ('C3', 'U', '+U', {'+U'}, 'the unity of a class is carried by the classes it subsumes'),
    ('C4', 'U', '~U', {'~U'}, 'the anti-unity of a class is carried by the classes it subsumes'),
    ('C5', 'D', '+D', {'+D'}, 'the dependence of a class is carried by the classes it subsumes'),
)


def load_tbox(path: Path) -> tuple[Graph, dict[str, str]]:
    g = Graph()
    g.parse(path, format='turtle')
    return g, {prefix: str(ns) for prefix, ns in g.namespaces()}


def curie(iri: URIRef, prefixes: dict[str, str]) -> str:
    best = max(((p, ns) for p, ns in prefixes.items() if p and str(iri).startswith(ns)),
               key=lambda pn: len(pn[1]), default=None)
    return f'{best[0]}:{str(iri)[len(best[1]):]}' if best else f'<{iri}>'


def hierarchy(g: Graph) -> dict[URIRef, set[URIRef]]:
    """Direct named superclasses of each named class (asserted, without a reasoner)."""
    parents: dict[URIRef, set[URIRef]] = defaultdict(set)
    for s, o in g.subject_objects(RDFS.subClassOf):
        if isinstance(s, URIRef) and isinstance(o, URIRef) and o != OWL.Thing:
            parents[s].add(o)
    for whole, members in g.subject_objects(OWL.disjointUnionOf):
        for member in Collection(g, members):
            if isinstance(member, URIRef):
                parents[member].add(whole)
    for s, o in g.subject_objects(OWL.equivalentClass):
        if isinstance(s, URIRef) and isinstance(o, URIRef):
            parents[s].add(o)
            parents[o].add(s)
    return parents


def ancestors(cls: URIRef, parents: dict[URIRef, set[URIRef]]) -> set[URIRef]:
    seen: set[URIRef] = set()
    todo = list(parents.get(cls, ()))
    while todo:
        c = todo.pop()
        if c not in seen and c != cls:
            seen.add(c)
            todo.extend(parents.get(c, ()))
    return seen


def classes_to_tag(g: Graph, parents: dict[URIRef, set[URIRef]]) -> set[URIRef]:
    own = {c for c in g.subjects(RDF.type, OWL.Class) if isinstance(c, URIRef) and str(c).startswith(PIIRRITE)}
    return own | {a for c in own for a in ancestors(c, parents)}


def read_tags(path: Path, prefixes: dict[str, str]) -> tuple[dict[URIRef, dict[str, str]], list[str]]:
    tags: dict[URIRef, dict[str, str]] = {}
    errors: list[str] = []
    with path.open(encoding='utf-8-sig', newline='') as f:
        for n, row in enumerate(csv.DictReader(f), start=2):
            name = (row.get('class') or '').strip()
            prefix, _, local = name.partition(':')
            if prefix not in prefixes or not local:
                errors.append(f'line {n}: unreadable class "{name}" (prefix unknown to the TBox?)')
                continue
            iri = URIRef(prefixes[prefix] + local)
            if iri in tags:
                errors.append(f'line {n}: {name} tagged twice')
            values = {}
            for m in META:
                v = (row.get(m) or '').strip().replace('−', '-').replace('¬', '~')
                if v not in ALLOWED[m]:
                    errors.append(f'line {n}: {name}, {m} = "{v}" (allowed: {", ".join(sorted(ALLOWED[m]))})')
                values[m] = v
            tags[iri] = values
    return tags, errors


def check(tags: dict[URIRef, dict[str, str]], expected: set[URIRef], parents: dict[URIRef, set[URIRef]],
          prefixes: dict[str, str]) -> dict:
    name = lambda c: curie(c, prefixes)
    missing = sorted(name(c) for c in expected - tags.keys())
    extra = sorted(name(c) for c in tags.keys() - expected)
    violations = []
    for p in sorted(tags, key=name):
        for q in sorted(ancestors(p, parents) & tags.keys(), key=name):
            for code, m, q_value, p_allowed, rule in CONSTRAINTS:
                if tags[q][m] == q_value and tags[p][m] not in p_allowed:
                    violations.append({'constraint': code, 'rule': rule, 'subsuming': name(q),
                                       'subsumed': name(p), 'values': f'{name(q)} {q_value}, {name(p)} {tags[p][m]}'})
    sortal = sorted(name(c) for c in tags if tags[c]['I'] == '-I'
                    and not any(tags.get(a, {}).get('I') == '+I' for a in ancestors(c, parents)))
    return {'untagged': missing, 'outside_tbox': extra, 'violations': violations, 'without_identity': sortal,
            'distribution': {m: dict(Counter(t[m] for t in tags.values())) for m in META}}


def cohen_kappa(a: list[str], b: list[str]) -> float | None:
    n = len(a)
    if n == 0:
        return None
    observed = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    expected = sum(ca[k] * cb[k] for k in ca.keys() | cb.keys()) / (n * n)
    return None if expected == 1 else (observed - expected) / (1 - expected)


def agreement(annotators: dict[str, dict[URIRef, dict[str, str]]], prefixes: dict[str, str]) -> list[dict]:
    pairs = []
    for (na, ta), (nb, tb) in combinations(annotators.items(), 2):
        common = sorted(ta.keys() & tb.keys(), key=lambda c: curie(c, prefixes))
        pair = {'annotators': [na, nb], 'common_classes': len(common), 'per_meta_property': {}}
        for m in META:
            xa, xb = [ta[c][m] for c in common], [tb[c][m] for c in common]
            k = cohen_kappa(xa, xb)
            pair['per_meta_property'][m] = {
                'agreement': sum(x == y for x, y in zip(xa, xb)), 'kappa': None if k is None else round(k, 3),
                'disagreements': [f'{curie(c, prefixes)}: {x} / {y}' for c, x, y in zip(common, xa, xb) if x != y]}
        pairs.append(pair)
    return pairs


def main() -> int:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('tags', nargs='+', type=Path, help='tag files (CSV), one per annotator')
    parser.add_argument('--tbox', type=Path, default=DEFAULT_TBOX)
    parser.add_argument('--json', type=Path, help='also writes the report as JSON')
    args = parser.parse_args()

    g, prefixes = load_tbox(args.tbox)
    parents = hierarchy(g)
    expected = classes_to_tag(g, parents)
    print(f'TBox: {args.tbox} ({len(g)} triples); {len(expected)} classes to tag '
          f'(PIIRRITE classes and the named classes that subsume them)')

    report = {'tbox': str(args.tbox), 'classes_to_tag': sorted(curie(c, prefixes) for c in expected),
              'annotators': {}}
    annotators: dict[str, dict[URIRef, dict[str, str]]] = {}
    status = 0
    for path in args.tags:
        label = path.stem.removeprefix('tags-')
        tags, errors = read_tags(path, prefixes)
        result = check(tags, expected, parents, prefixes)
        result['format_errors'] = errors
        report['annotators'][label] = result
        annotators[label] = tags
        print(f'\n== Annotator {label} ({path}) ' + '=' * 40)
        for e in errors:
            print(f'  ERROR     {e}')
        for c in result['untagged']:
            print(f'  ERROR     {c} is not tagged')
        for c in result['outside_tbox']:
            print(f'  note      {c} is tagged but is not to be tagged (absent from the hierarchy of the TBox)')
        for v in result['violations']:
            print(f'  VIOLATION {v["constraint"]}: {v["subsumed"]} ⊑ {v["subsuming"]} ({v["values"]}): {v["rule"]}')
        for c in result['without_identity']:
            print(f'  warning   {c}: -I without a +I subsuming class (sortal individuation)')
        print(f'  Summary: {len(result["violations"])} violation(s), {len(result["without_identity"])} individuation '
              f'warning(s), distribution {result["distribution"]}')
        if errors or result['untagged']:
            status = max(status, 1)
        if result['violations']:
            status = 2

    if len(annotators) > 1:
        report['agreement'] = agreement(annotators, prefixes)
        print('\n== Inter-annotator agreement ' + '=' * 40)
        for pair in report['agreement']:
            a, b = pair['annotators']
            print(f'  {a} / {b} ({pair["common_classes"]} common classes)')
            for m, r in pair['per_meta_property'].items():
                k = '—' if r['kappa'] is None else f'{r["kappa"]:.3f}'
                print(f'    {m}: {r["agreement"]}/{pair["common_classes"]} identical, κ = {k}')
                for d in r['disagreements']:
                    print(f'        {d}')

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(f'\nJSON report: {args.json}')
    return status


if __name__ == '__main__':
    sys.exit(main())
