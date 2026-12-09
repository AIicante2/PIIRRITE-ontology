"""Data sources of the ABox: one class per source.

To add a source (a file or an API feed), write a subclass of `base.Source` (or `base.FileSource`) in a new module and
add it to `SOURCES`.
"""
from .meteo import MeteoSource
from .osm import OsmSource
from .pollen import PollenSource

SOURCES = {s.id: s for s in (OsmSource(), PollenSource(), MeteoSource())}
