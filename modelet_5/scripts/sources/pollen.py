"""Pollen source: simulated pollen zones (scripts/data/pollen.csv), temporary.

Dataset: https://w3id.org/piirrite/data/dataset/pollen (triples in the graph …/graph/environment)

Dynamic context: one pollen zone per line of the file (`pcv:PollenZone`, circle converted into a polygon), with its
intensity (`pcv:PollenIntensity`, a decimal from 0 to 1) and its type (`pcv:PollenType`), valid from day
`valid_from` included to day `valid_from + valid_duration_days` (`xsd:date` bounds). See `context`.
"""
from __future__ import annotations

import csv
from datetime import date, timedelta
from pathlib import Path

from rdflib import Graph

from .base import CC_BY_SA, BuildContext, FileSource, circle_to_polygon_wkt, entity_iri, init_graph, legacy_origin, pcv
from .context import add_interval, add_value, add_zone, fields, value_labels


class PollenSource(FileSource):
    id = 'pollen'
    file = 'scripts/data/pollen.csv'
    media_type = 'text/csv'
    title = {'fr': 'Pollen (données simulées)', 'en': 'Pollen (synthetic data)'}
    description = {'fr': 'Zones circulaires de pollen simulées sur le campus, avec type, intensité et durée de validité. '
                         'Données temporaires, en attendant une source réelle.',
                   'en': 'Synthetic circular pollen zones on the campus, with type, intensity and validity period. '
                         'Temporary data, until a real source is available.'}
    license = CC_BY_SA
    rights_holder = 'PIIRRITE'
    synthetic = True

    def read(self, path: Path) -> list[dict]:
        with open(path, 'r', encoding='utf-8') as f:
            return list(csv.DictReader(f))

    def build(self, raw: list[dict], context: BuildContext) -> Graph:
        g = init_graph()
        spec = fields(self.id)
        type_labels = value_labels('pollen_type')
        for line in raw:
            zone = entity_iri(f'{legacy_origin(self.dataset)}#{line["zone_id"]}')
            fr, en = type_labels.get(line['pollen_type'], (line['pollen_type'],) * 2)
            add_zone(g, zone, pcv.PollenZone, circle_to_polygon_wkt(line['shape']),
                     (f'Zone pollinique {line["zone_id"]} ({fr})', f'Pollen zone {line["zone_id"]} ({en})'), self.dataset)
            begin = date.fromisoformat(line['valid_from'])
            interval = add_interval(g, zone, begin, begin + timedelta(days=int(line['valid_duration_days'])),
                                    in_series=False)
            for key in ('intensity', 'pollen_type'):
                add_value(g, zone, spec[key], line[key], interval)
        return g
