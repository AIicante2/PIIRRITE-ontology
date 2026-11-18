"""Contrôle OntoClean des classes de PIIRRITE (étape 9 du protocole, phase 2).

Ce qui est vérifiable automatiquement, une fois les méta-propriétés attribuées à la main :

  1. complétude et forme des tags : chaque classe de PIIRRITE, et chaque classe nommée qui la subsume, a une valeur
     admise pour R (+R, -R, ~R), I (+I, -I), U (+U, -U, ~U) et D (+D, -D) ;
  2. contraintes de subsomption (Guarino & Welty, « An Overview of OntoClean », Handbook on Ontologies, 2009), pour
     toute paire q ⊒ p de la clôture transitive de la hiérarchie assertée :
       C1  q anti-rigide (~R)           ⇒  p anti-rigide (~R)
       C2  q porte une identité (+I)    ⇒  p aussi (+I)
       C3  q porte une unité (+U)       ⇒  p aussi (+U)
       C4  q anti-unitaire (~U)         ⇒  p aussi (~U)
       C5  q dépendante (+D)            ⇒  p aussi (+D)
     C2 et C3 ne contrôlent que la présence d'un critère, pas qu'il s'agit du même critère : cela reste au jugement ;
  3. avertissement d'individuation sortale (« pas d'entité sans identité ») : une classe -I dont aucune classe qui la
     subsume ne porte d'identité ;
  4. accord entre annotateurs, quand plusieurs fichiers de tags sont donnés : κ de Cohen par méta-propriété, pour
     chaque paire d'annotateurs, et liste des désaccords.

La hiérarchie est celle qui est assertée dans la TBox (rdfs:subClassOf entre classes nommées, membres des
owl:disjointUnionOf, équivalences entre classes nommées), sans raisonneur.

Format d'un fichier de tags (CSV, UTF-8) : colonnes classe, R, I, U, D, et éventuellement confiance, justification ;
la classe s'écrit en CURIE (piirrite:Requirement, geo:Feature…), avec les préfixes de la TBox.

Usage, depuis la racine du dépôt :
  python eval/ontoclean/check_ontoclean.py eval/ontoclean/tags-A1.csv [tags-A2.csv …] [--tbox …] [--json rapport.json]

Code de sortie : 0 sans violation, 1 si un fichier de tags est incomplet ou mal formé, 2 si une contrainte est violée.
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

#: (code, méta-propriété, valeur de la classe qui subsume, valeurs admises pour la classe subsumée, énoncé)
CONSTRAINTS = (
    ('C1', 'R', '~R', {'~R'}, 'une classe anti-rigide ne subsume que des classes anti-rigides'),
    ('C2', 'I', '+I', {'+I'}, "l'identité d'une classe est portée par les classes qu'elle subsume"),
    ('C3', 'U', '+U', {'+U'}, "l'unité d'une classe est portée par les classes qu'elle subsume"),
    ('C4', 'U', '~U', {'~U'}, "l'anti-unité d'une classe est portée par les classes qu'elle subsume"),
    ('C5', 'D', '+D', {'+D'}, 'la dépendance d\'une classe est portée par les classes qu\'elle subsume'),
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
    """Super-classes nommées directes de chaque classe nommée (assertées, sans raisonneur)."""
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
            name = (row.get('classe') or '').strip()
            prefix, _, local = name.partition(':')
            if prefix not in prefixes or not local:
                errors.append(f'ligne {n} : classe « {name} » illisible (préfixe inconnu de la TBox ?)')
                continue
            iri = URIRef(prefixes[prefix] + local)
            if iri in tags:
                errors.append(f'ligne {n} : {name} taguée deux fois')
            values = {}
            for m in META:
                v = (row.get(m) or '').strip().replace('−', '-').replace('¬', '~')
                if v not in ALLOWED[m]:
                    errors.append(f'ligne {n} : {name}, {m} = « {v} » (admis : {", ".join(sorted(ALLOWED[m]))})')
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
                    violations.append({'contrainte': code, 'regle': rule, 'subsumante': name(q),
                                       'subsumee': name(p), 'valeurs': f'{name(q)} {q_value}, {name(p)} {tags[p][m]}'})
    sortal = sorted(name(c) for c in tags if tags[c]['I'] == '-I'
                    and not any(tags.get(a, {}).get('I') == '+I' for a in ancestors(c, parents)))
    return {'non_taguees': missing, 'hors_tbox': extra, 'violations': violations, 'sans_identite': sortal,
            'repartition': {m: dict(Counter(t[m] for t in tags.values())) for m in META}}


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
        pair = {'annotateurs': [na, nb], 'classes_communes': len(common), 'par_meta_propriete': {}}
        for m in META:
            xa, xb = [ta[c][m] for c in common], [tb[c][m] for c in common]
            k = cohen_kappa(xa, xb)
            pair['par_meta_propriete'][m] = {
                'accord': sum(x == y for x, y in zip(xa, xb)), 'kappa': None if k is None else round(k, 3),
                'desaccords': [f'{curie(c, prefixes)} : {x} / {y}' for c, x, y in zip(common, xa, xb) if x != y]}
        pairs.append(pair)
    return pairs


def main() -> int:
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('tags', nargs='+', type=Path, help='fichiers de tags (CSV), un par annotateur')
    parser.add_argument('--tbox', type=Path, default=DEFAULT_TBOX)
    parser.add_argument('--json', type=Path, help='écrit aussi le rapport en JSON')
    args = parser.parse_args()

    g, prefixes = load_tbox(args.tbox)
    parents = hierarchy(g)
    expected = classes_to_tag(g, parents)
    print(f'TBox : {args.tbox} ({len(g)} triplets) ; {len(expected)} classes à taguer '
          f'(classes de PIIRRITE et classes nommées qui les subsument)')

    report = {'tbox': str(args.tbox), 'classes_a_taguer': sorted(curie(c, prefixes) for c in expected),
              'annotateurs': {}}
    annotators: dict[str, dict[URIRef, dict[str, str]]] = {}
    status = 0
    for path in args.tags:
        label = path.stem.removeprefix('tags-')
        tags, errors = read_tags(path, prefixes)
        result = check(tags, expected, parents, prefixes)
        result['erreurs_de_format'] = errors
        report['annotateurs'][label] = result
        annotators[label] = tags
        print(f'\n== Annotateur {label} ({path}) ' + '=' * 40)
        for e in errors:
            print(f'  ERREUR    {e}')
        for c in result['non_taguees']:
            print(f'  ERREUR    {c} n\'est pas taguée')
        for c in result['hors_tbox']:
            print(f'  remarque  {c} est taguée mais n\'est pas à taguer (absente de la hiérarchie de la TBox)')
        for v in result['violations']:
            print(f'  VIOLATION {v["contrainte"]} : {v["subsumee"]} ⊑ {v["subsumante"]} ({v["valeurs"]}) : {v["regle"]}')
        for c in result['sans_identite']:
            print(f'  avertis.  {c} : -I sans classe subsumante +I (individuation sortale)')
        print(f'  Bilan : {len(result["violations"])} violation(s), {len(result["sans_identite"])} avertissement(s) '
              f'd\'individuation, répartition {result["repartition"]}')
        if errors or result['non_taguees']:
            status = max(status, 1)
        if result['violations']:
            status = 2

    if len(annotators) > 1:
        report['accord'] = agreement(annotators, prefixes)
        print('\n== Accord entre annotateurs ' + '=' * 40)
        for pair in report['accord']:
            a, b = pair['annotateurs']
            print(f'  {a} / {b} ({pair["classes_communes"]} classes communes)')
            for m, r in pair['par_meta_propriete'].items():
                k = '—' if r['kappa'] is None else f'{r["kappa"]:.3f}'
                print(f'    {m} : {r["accord"]}/{pair["classes_communes"]} identiques, κ = {k}')
                for d in r['desaccords']:
                    print(f'        {d}')

    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(f'\nRapport JSON : {args.json}')
    return status


if __name__ == '__main__':
    sys.exit(main())
