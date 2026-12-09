"""Writes `Competency Questions/XCQs.md` from the headers of the queries `modelet_5/queries/xcq/XCQ_*.rq`.

The queries are the only source: question (EN, FR), what it checks, expected answer (`# expected: …`).

Usage, from the root of the repository:
  python -m modelet_5.scripts.xcq_doc
"""
from pathlib import Path

from utilities.utilities import get_current_path

MODELET = Path(get_current_path()).parent
XCQ = MODELET / 'queries' / 'xcq'
OUT = MODELET.parent / 'Competency Questions' / 'XCQs.md'

GROUPS = {
    'A': ('Entities and geometry', 'Entités et géométrie'),
    'B': ('Navigation graph', 'Graphe de navigation'),
    'C': ('Property values and vocabulary', 'Valeurs de propriété et vocabulaire'),
    'D': ('Time and context', 'Temps et contexte dynamique'),
    'E': ('Requirements and shared Conditions', 'Exigences et Conditions partagées (jeu d’essai)'),
    'F': ('Matching requirements with the environment', 'Rencontre exigences × environnement'),
    'G': ('Provenance and metadata', 'Provenance et métadonnées'),
}

lines = [
    '# Extended validation competency questions (XCQ)',
    '',
    'This file is **generated** from the headers of the queries `modelet_5/queries/xcq/XCQ_*.rq`: edit the queries,',
    'then regenerate it. The XCQs live next to the competency questions of the paper (`CQs.md`: SCQ, RCQ, VCQ, FCQ)',
    'without replacing them. They are more exhaustive and **each one carries its expected answer**:',
    '`modelet_5/scripts/validation.py` runs them (pyoxigraph, FROM clauses kept as for Fuseki) and gives a verdict:',
    'pass, fail or informative. Each question is given in English, then in French.',
    '',
    'Expected answer rules (`# expected:` lines of each query):',
    '- `rows = n`, `rows >= n`, `rows <= n`: number of rows of the result;',
    '- `ask = true|false`: answer of an ASK query;',
    '- `?variable = value` (or `!=`, `>=`, `<=`): applies to **every** row; numeric value, `"text"` or `<IRI>`;',
    '- `informative`: no verdict, the answer is to be read.',
    '',
    'Groups E and F rely on a test set (`queries/xcq/fixtures/rules-profiles.trig`: shared Conditions and three',
    'profiles, IRIs in `example.org`) loaded into the graphs `graph/rules` and `graph/profiles` of the local store',
    'only.',
    '',
    'Operator convention (comment of `piirrite:hasOperator`): **required value OPERATOR observed value**.',
    '"Intensity lower than 0.5" is therefore written `0.5 GREATER_THAN intensity`.',
]

files = sorted(XCQ.glob('XCQ_*.rq'))
current = None
for path in files:
    text = path.read_text(encoding='utf-8')
    head = [l[2:] for l in text.splitlines() if l.startswith('# ')]
    code = path.stem.split('_')[1]
    en = head[0].split('. ', 1)[1]
    fr = head[1]
    checks = next(h for h in head if h.startswith('Checks: '))[len('Checks: '):]
    expected = [h[len('expected: '):] for h in head if h.startswith('expected: ')]
    if code[0] != current:
        current = code[0]
        title_en, title_fr = GROUPS[current]
        lines += ['', f'# Group {current} — {title_en}', f'*{title_fr}*']
    lines += ['', f'### $XCQ_{{{code}}}$', en, f'*{fr}*', '',
              f'*Checks:* {checks}', '',
              f'*Expected answer:* {"; ".join(f"`{e}`" for e in expected)} — '
              f'[`{path.name}`](../modelet_5/queries/xcq/{path.name})']

OUT.write_text('\n'.join(lines) + '\n', encoding='utf-8')
print(f'{len(files)} XCQ -> {OUT.relative_to(MODELET.parent)}')
