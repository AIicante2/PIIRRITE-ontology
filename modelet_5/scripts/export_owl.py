"""Écrit `PIIRRITE.owl` (racine du dépôt) à partir de `modelet_5/TBox.ttl`, seule source de la TBox.

`PIIRRITE.owl` était tenu à la main dans Protégé (OWL/XML) et divergeait de `TBox.ttl` ; Protégé y avait aussi recopié
quelque 300 déclarations de termes importés (QUDT, VAEM, schema.org…). Depuis le 2026-11-13, il est **généré** : même
graphe RDF que `TBox.ttl`, sérialisé en RDF/XML (lisible par Protégé, l'OWL API, Widoco, Jena). Ne plus l'éditer : on
édite `TBox.ttl`, puis on relance ce script.

Usage, depuis la racine du dépôt :
  python -m modelet_5.scripts.export_owl
"""
from pathlib import Path

import rdflib
from rdflib import Graph
from rdflib.compare import isomorphic

from utilities.utilities import get_current_path

MODELET = Path(get_current_path()).parent
TBOX = MODELET / 'TBox.ttl'
OWL = MODELET.parent / 'PIIRRITE.owl'

# garder les formes lexicales telles quelles : rdflib réécrirait "INF"^^xsd:double en « inf », invalide en XSD
rdflib.NORMALIZE_LITERALS = False
tbox = Graph().parse(TBOX, format='turtle')
OWL.write_text(tbox.serialize(format='xml'), encoding='utf-8')
back = Graph().parse(OWL, format='xml')
if not isomorphic(tbox, back):
    raise SystemExit(f'{OWL.name} ne relit pas le même graphe que {TBOX.name}')
print(f'{len(tbox)} triplets : {TBOX.relative_to(MODELET.parent)} -> {OWL.name} (relu à l’identique)')
