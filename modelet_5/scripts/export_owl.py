"""Writes `PIIRRITE.owl` (root of the repository) from `modelet_5/TBox.ttl`, the only source of the TBox.

`PIIRRITE.owl` is **generated**: the same RDF graph as `TBox.ttl`, serialised as RDF/XML (readable by Protégé, the OWL
API, Widoco, Jena). Do not edit it: edit `TBox.ttl`, then run this script again.

Usage, from the root of the repository:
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

# keep lexical forms as they are: rdflib would rewrite "INF"^^xsd:double as "inf", which is invalid in XSD
rdflib.NORMALIZE_LITERALS = False
tbox = Graph().parse(TBOX, format='turtle')
OWL.write_text(tbox.serialize(format='xml'), encoding='utf-8')
back = Graph().parse(OWL, format='xml')
if not isomorphic(tbox, back):
    raise SystemExit(f'{OWL.name} does not read back the same graph as {TBOX.name}')
print(f'{len(tbox)} triples: {TBOX.relative_to(MODELET.parent)} -> {OWL.name} (read back identically)')
