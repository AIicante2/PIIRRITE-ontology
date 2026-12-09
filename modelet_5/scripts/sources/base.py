"""Common ground of the ABox data sources.

Each source (a static file today, an API feed tomorrow):
  1. loads its raw data (`load`);
  2. translates it into PIIRRITE triples (`build`), written to its own file (`ABox/environment/<source>.ttl`);
  3. describes itself as a dataset (`describe`, `…/data/dataset/<source>`, in the metadata graph):
     origin, licence, checksum, update frequency.

The files stay separate (one semantic description per source, which can be regenerated on its own), but the whole
environment is merged into a single named graph, `…/graph/environment`, the only one queried. The provenance of an
entity is given by `dcterms:source`; that of a dataset by its description.
"""
from __future__ import annotations

import hashlib
import math
import re
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from rdflib import Graph, Literal, Namespace, URIRef
from rdflib.namespace import DCAT, DCTERMS, OWL, PROV, RDF, RDFS, SKOS, XSD

piirrite = Namespace('https://w3id.org/piirrite/core#')
pcv      = Namespace('https://w3id.org/piirrite/vocabulary#')
data    = Namespace('https://w3id.org/piirrite/data/')   # hierarchical IRIs, with "/"
environment = Namespace(data + 'environment/')
datasets = Namespace(data + 'dataset/')       # one dataset per source: …/data/dataset/osm
#: namespace of the v5 UUIDs of environment entities. Frozen on the former data namespace (before the move to w3id)
#: so that the UUIDs, which are opaque, stay stable from one generation to the next.
ENTITY_UUID_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, 'http://piirrite.univ-lyon1.fr/data/environment/')
#: former dataset namespace: the origins of the pollen and weather zones are still expressed in it (same reason)
LEGACY_DATASETS = 'http://piirrite.univ-lyon1.fr/data/dataset/'


def legacy_origin(dataset) -> str:
    """IRI of a dataset in the former namespace, to compute stable UUIDs (see ENTITY_UUID_NAMESPACE)."""
    return LEGACY_DATASETS + str(dataset).removeprefix(str(datasets))
osm      = Namespace('https://www.openstreetmap.org/')
saref    = Namespace('https://saref.etsi.org/core/')
geo      = Namespace('http://www.opengis.net/ont/geosparql#')
sf       = Namespace('http://www.opengis.net/ont/sf#')
time     = Namespace('http://www.w3.org/2006/time#')
spdx     = Namespace('http://spdx.org/rdf/terms#')
freq     = Namespace('http://publications.europa.eu/resource/authority/frequency/')

GRAPH = 'https://w3id.org/piirrite/graph/'
ENVIRONMENT_GRAPH = URIRef(GRAPH + 'environment')
METADATA_GRAPH = URIRef(GRAPH + 'metadata')
TEMPLATES_GRAPH = URIRef(GRAPH + 'templates')

ODBL = URIRef('https://opendatacommons.org/licenses/odbl/1-0/')
CC_BY_SA = URIRef('https://creativecommons.org/licenses/by-sa/4.0/')


def entity_iri(origin: str) -> URIRef:
    """Opaque IRI of an environment entity: `…/data/environment/<uuid>`.

    The IRI says nothing about the source (an entity may be described by several sources; its provenance is given by
    `dcterms:source`). The UUID (version 5) is computed from the original identifier of the element (for OSM, its IRI
    `https://www.openstreetmap.org/way/123`): the same entity therefore keeps the same IRI from one generation to the
    next, without a mapping table. This UUID must never be interpreted.
    """
    return environment[str(uuid.uuid5(ENTITY_UUID_NAMESPACE, origin))]


def init_graph() -> Graph:
    g = Graph()
    for prefix, ns in (('piirrite', piirrite), ('pcv', pcv), ('rdfs', RDFS), ('owl', OWL), ('xsd', XSD),
                       ('geo', geo), ('sf', sf), ('saref', saref), ('time', time), ('skos', SKOS),
                       ('dcat', DCAT), ('dcterms', DCTERMS), ('prov', PROV), ('spdx', spdx), ('freq', freq)):
        g.bind(prefix, ns)
    return g


@dataclass
class BuildContext:
    """What all sources share during a generation."""
    vocabulary: Graph          # SKOS glossary (GoT.ttl)
    generated_at: datetime     # time of the generation, with its time zone
    modelet_dir: Path


class Source(ABC):
    """A data source that feeds a named graph of the environment."""

    #: short identifier, used in IRIs and file names
    id: str
    #: graph family: 'environment' (map, context)…
    family: str = 'environment'
    title: dict[str, str]
    description: dict[str, str]
    license: URIRef
    rights_holder: str
    #: update frequency (EU "frequency" vocabulary): NEVER for a frozen snapshot
    periodicity: URIRef = freq.NEVER
    #: simulated (temporary) rather than measured data
    synthetic: bool = False

    @property
    def dataset(self) -> URIRef:
        """The dataset of the source (dcat:Dataset), described in the metadata graph."""
        return datasets[self.id]

    @property
    def graph(self) -> URIRef:
        """The named graph its triples go to: one per family (`…/graph/environment`), the only one queried."""
        return URIRef(GRAPH + self.family)

    @abstractmethod
    def load(self, context: BuildContext) -> Any:
        """Loads the raw data (file, API call…)."""

    @abstractmethod
    def build(self, raw: Any, context: BuildContext) -> Graph:
        """Translates the raw data into PIIRRITE triples."""

    def distribution(self, g: Graph) -> URIRef | None:
        """Describes where the raw data comes from; returns the distribution node."""
        return None

    def extra_metadata(self, raw: Any, g: Graph) -> None:
        """Source-specific metadata (e.g. date of the latest OSM edit)."""

    def describe(self, raw: Any, data: Graph, context: BuildContext) -> Graph:
        g = init_graph()
        ds = self.dataset
        g.add((ds, RDF.type, DCAT.Dataset))
        g.add((ds, DCTERMS.isPartOf, self.graph))
        for lang, text in self.title.items():
            g.add((ds, DCTERMS.title, Literal(text, lang=lang)))
        for lang, text in self.description.items():
            g.add((ds, DCTERMS.description, Literal(text, lang=lang)))
        g.add((ds, DCTERMS.license, self.license))
        g.add((ds, DCTERMS.rightsHolder, Literal(self.rights_holder)))
        g.add((ds, DCTERMS.accrualPeriodicity, self.periodicity))
        if self.synthetic:
            g.add((ds, DCAT.keyword, Literal('données simulées', lang='fr')))
            g.add((ds, DCAT.keyword, Literal('synthetic data', lang='en')))
        g.add((ds, PROV.generatedAtTime, Literal(context.generated_at.isoformat(timespec='seconds'),
                                                  datatype=XSD.dateTimeStamp)))
        g.add((ds, URIRef('http://rdfs.org/ns/void#triples'), Literal(len(data), datatype=XSD.integer)))
        dist = self.distribution(g)
        if dist is not None:
            g.add((ds, DCAT.distribution, dist))
            g.add((ds, PROV.wasDerivedFrom, dist))
        self.extra_metadata(raw, g)
        return g


class FileSource(Source):
    """A source frozen in a file, kept with the modelet (`scripts/data/`)."""

    #: path relative to the modelet
    file: str
    media_type: str

    def path(self, context: BuildContext) -> Path:
        return context.modelet_dir / self.file

    def distribution(self, g: Graph) -> URIRef | None:
        dist = URIRef(f'{self.dataset}/distribution')
        p = self._path
        g.add((dist, RDF.type, DCAT.Distribution))
        g.add((dist, DCTERMS.identifier, Literal(self.file)))
        g.add((dist, DCAT.mediaType, URIRef('https://www.iana.org/assignments/media-types/' + self.media_type)))
        g.add((dist, DCAT.byteSize, Literal(p.stat().st_size, datatype=XSD.nonNegativeInteger)))
        checksum = URIRef(f'{dist}/checksum')
        g.add((dist, spdx.checksum, checksum))
        g.add((checksum, RDF.type, spdx.Checksum))
        g.add((checksum, spdx.algorithm, spdx.checksumAlgorithm_sha256))
        g.add((checksum, spdx.checksumValue, Literal(sha256(p), datatype=XSD.hexBinary)))
        return dist

    def load(self, context: BuildContext) -> Any:
        self._path = self.path(context)
        return self.read(self._path)

    @abstractmethod
    def read(self, path: Path) -> Any:
        """Reads the file."""


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def circle_to_polygon_wkt(circle: str, num_points: int = 36) -> str:
    match = re.match(r"CIRCLE\(([^,]+),([^,]+),([^)]+)\)", circle)
    if match is None:
        return ''

    lat, lon, radius = map(float, match.groups())

    # Radius converted to degrees
    # 1 degree of latitude ≈ 111320 metres
    radius_lat = radius / 111320
    radius_lon = radius / (111320 * math.cos(math.radians(lat)))

    points = []
    for i in range(num_points):
        angle = 2 * math.pi * i / num_points
        point_lat = lat + radius_lat * math.sin(angle)
        point_lon = lon + radius_lon * math.cos(angle)
        points.append(f"{point_lon} {point_lat}")

    # Close the polygon (repeat the first point)
    points.append(points[0])

    return f"POLYGON(({', '.join(points)}))"


def point_to_polygon_wkt(lat: str, lon: str, shape: dict[str, str | int]) -> str:
    if shape['shape'] == 'circle':
        return circle_to_polygon_wkt(f"CIRCLE({lat},{lon},{shape['radius']})")

    return ''


def utc_now() -> datetime:
    return datetime.now(timezone.utc).astimezone()
