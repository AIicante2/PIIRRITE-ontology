"""Écrit `Competency Questions/XCQs.md` à partir des en-têtes des requêtes `modelet_5/queries/xcq/XCQ_*.rq`.

Les requêtes sont la seule source : question (FR, EN), ce qu'elle vérifie, réponse attendue (`# attendu : …`).

Usage, depuis la racine du dépôt :
  python -m modelet_5.scripts.xcq_doc
"""
from pathlib import Path

from utilities.utilities import get_current_path

MODELET = Path(get_current_path()).parent
XCQ = MODELET / 'queries' / 'xcq'
OUT = MODELET.parent / 'Competency Questions' / 'XCQs.md'

GROUPS = {
    'A': ('Entities and geometry', 'Entités et géométrie'),
    'B': ('Navigation graph', 'Graphe de navigation (D1 : le graphe vit dans le KG)'),
    'C': ('Property values and vocabulary', 'Valeurs de propriété et vocabulaire'),
    'D': ('Time and context', 'Temps et contexte dynamique'),
    'E': ('Requirements and shared Conditions', 'Exigences et Conditions partagées (jeu d’essai)'),
    'F': ('Matching requirements with the environment', 'Rencontre exigences × environnement (compilateur)'),
    'G': ('Provenance and metadata', 'Provenance et métadonnées'),
}

lines = [
    '# Extended validation competency questions (XCQ)',
    '',
    'Ce fichier est **généré** à partir des en-têtes des requêtes `modelet_5/queries/xcq/XCQ_*.rq` : modifier les',
    'requêtes, puis régénérer. Les XCQ vivent à côté des questions de compétence de l’article (`CQs.md` : SCQ, RCQ,',
    'VCQ, FCQ) sans les remplacer. Elles sont plus exhaustives et **chacune porte sa réponse attendue** :',
    '`modelet_5/scripts/validation.py` les exécute (pyoxigraph, clauses FROM gardées comme pour Fuseki) et rend un',
    'verdict réussi / échec / informatif.',
    '',
    'Règles de réponse attendue (lignes `# attendu :` de chaque requête) :',
    '- `lignes = n`, `lignes >= n`, `lignes <= n` : nombre de lignes du résultat ;',
    '- `ask = vrai|faux` : réponse d’une requête ASK ;',
    '- `?variable = valeur` (ou `!=`, `>=`, `<=`) : vaut pour **toutes** les lignes ; valeur numérique, `"texte"` ou',
    '  `<IRI>` ;',
    '- `informatif` : pas de verdict, la réponse est à lire.',
    '',
    'Les groupes E et F s’appuient sur un jeu d’essai (`queries/xcq/fixtures/rules-profiles.trig` : Conditions',
    'partagées et trois profils, IRI en `example.org`) chargé dans les graphes `graph/rules` et `graph/profiles` du',
    'magasin local seulement. Il sera remplacé par les vraies Conditions partagées à l’étape 3.',
    '',
    'Convention des opérateurs (commentaire de `piirrite:hasOperator`) : **valeur exigée OPÉRATEUR valeur observée**.',
    '« Intensité inférieure à 0,5 » s’écrit donc `0.5 GREATER_THAN intensité`.',
]

files = sorted(XCQ.glob('XCQ_*.rq'))
current = None
for path in files:
    text = path.read_text(encoding='utf-8')
    head = [l[2:] for l in text.splitlines() if l.startswith('# ')]
    code = path.stem.split('_')[1]
    fr = head[0].split('. ', 1)[1]
    en = head[1]
    checks = next(h for h in head if h.startswith('Vérifie : '))[len('Vérifie : '):]
    expected = [h[len('attendu : '):] for h in head if h.startswith('attendu : ')]
    if code[0] != current:
        current = code[0]
        title_en, title_fr = GROUPS[current]
        lines += ['', f'# Group {current} — {title_en}', f'*{title_fr}*']
    lines += ['', f'### $XCQ_{{{code}}}$', en, f'*{fr}*', '',
              f'*Checks:* {checks}', '',
              f'*Expected answer:* {" ; ".join(f"`{e}`" for e in expected)} — '
              f'[`{path.name}`](../modelet_5/queries/xcq/{path.name})']

OUT.write_text('\n'.join(lines) + '\n', encoding='utf-8')
print(f'{len(files)} XCQ -> {OUT.relative_to(MODELET.parent)}')
