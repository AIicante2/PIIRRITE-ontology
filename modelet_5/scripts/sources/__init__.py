"""Sources de données de l'ABox : une classe par source, un graphe nommé par source.

Pour ajouter une source (fichier ou flux d'API), écrire une sous-classe de `base.Source` (ou `base.FileSource`) dans
un nouveau module et l'ajouter à `SOURCES`.
"""
from .meteo import MeteoSource
from .osm import OsmSource
from .pollen import PollenSource

SOURCES = {s.id: s for s in (OsmSource(), PollenSource(), MeteoSource())}
