"""Source météo : mesures horaires simulées (scripts/data/meteo.json), temporaires.

Jeu de données : https://w3id.org/piirrite/data/dataset/meteo (triplets dans le graphe …/graph/environment)

Contexte dynamique (sous-étape 2.7) : **une seule zone météorologique** (`pcv:WeatherZone`), un cercle de
`RADIUS` mètres centré sur la position moyenne des relevés (les positions simulées varient de quelques centaines de
mètres d'un relevé à l'autre : du bruit, pas une information). Elle porte une **série horaire** : chaque relevé donne
une valeur par propriété (unités de la fiche : °C, %, km/h, mm, hPa), valable une heure à partir de son instant.
Les instants simulés n'ont pas de fuseau horaire : ils sont lus en heure locale du campus (`TIMEZONE`), arrondis à
la seconde et écrits en `xsd:dateTimeStamp` (avec décalage). Voir `context`.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path
from statistics import fmean
from zoneinfo import ZoneInfo

from rdflib import Graph

from .base import CC_BY_SA, BuildContext, FileSource, entity_iri, init_graph, legacy_origin, pcv, point_to_polygon_wkt
from .context import add_interval, add_value, add_zone, fields, stamp

TIMEZONE = ZoneInfo('Europe/Paris')
RADIUS = 3000            # mètres (rayon de l'ancienne génération)
STEP = timedelta(hours=1)


class MeteoSource(FileSource):
    id = 'meteo'
    file = 'scripts/data/meteo.json'
    media_type = 'application/json'
    title = {'fr': 'Météo (données simulées)', 'en': 'Weather (synthetic data)'}
    description = {'fr': 'Mesures météorologiques horaires simulées sur le campus (température, humidité, vent, '
                         'précipitations, nébulosité, pression). Données temporaires, en attendant une source réelle.',
                   'en': 'Synthetic hourly weather measurements on the campus (temperature, humidity, wind, '
                         'precipitation, cloud cover, pressure). Temporary data, until a real source is available.'}
    license = CC_BY_SA
    rights_holder = 'PIIRRITE'
    synthetic = True

    def read(self, path: Path) -> list[dict]:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f)

    def build(self, raw: list[dict], context: BuildContext) -> Graph:
        g = init_graph()
        spec = fields(self.id)
        zone = entity_iri(f'{legacy_origin(self.dataset)}#zone')
        lat = fmean(r['location']['latitude'] for r in raw)
        lon = fmean(r['location']['longitude'] for r in raw)
        add_zone(g, zone, pcv.WeatherZone,
                 point_to_polygon_wkt(f'{lat:.6f}', f'{lon:.6f}', {'shape': 'circle', 'radius': RADIUS}),
                 ('Zone météorologique du campus', 'Campus weather zone'), self.dataset)
        for record in raw:
            begin = datetime.fromisoformat(record['timestamp']).replace(microsecond=0, tzinfo=TIMEZONE)
            interval = add_interval(g, zone, begin, begin + STEP, in_series=True)
            for key, f in spec.items():
                add_value(g, zone, f, record[key], interval, suffix=stamp(begin))
        return g
