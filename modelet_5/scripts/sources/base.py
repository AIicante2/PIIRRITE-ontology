"""Socle commun des sources de données de l'ABox.

Chaque source (fichier statique aujourd'hui, flux d'API demain) :
  1. charge ses données brutes (`load`) ;
  2. les traduit en triplets PIIRRITE (`build`), écrits dans son propre fichier (`ABox/environment/<source>.ttl`) ;
  3. se décrit comme jeu de données (`describe`, `…/data/dataset/<source>`, dans le graphe des métadonnées) :
     origine, licence, empreinte, fréquence de mise à jour.

Les fichiers restent séparés (une description sémantisée par source, régénérable seule), mais tout l'environnement
est fusionné dans un seul graphe nommé, `…/graph/environment`, le seul requêté (décision du 2026-11-11). La provenance
d'une entité est portée par `dcterms:source` ; celle d'un jeu de données par sa description.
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
data    = Namespace('https://w3id.org/piirrite/data/')   # IRI hiérarchiques en « / » (section 3 de l'architecture)
environment = Namespace(data + 'environment/')
datasets = Namespace(data + 'dataset/')       # un jeu de données par source : …/data/dataset/osm
#: espace des UUID v5 des entités de l'environnement. Figé sur l'ancien espace de noms des données (avant le passage
#: en w3id le 2026-11-16) pour que les UUID, opaques, restent stables d'une génération à l'autre.
ENTITY_UUID_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, 'http://piirrite.univ-lyon1.fr/data/environment/')
#: ancien espace des jeux de données : les origines des zones de pollen et de météo y restent exprimées (même raison)
LEGACY_DATASETS = 'http://piirrite.univ-lyon1.fr/data/dataset/'


def legacy_origin(dataset) -> str:
    """IRI d'un jeu de données dans l'ancien espace, pour calculer des UUID stables (voir ENTITY_UUID_NAMESPACE)."""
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
    """IRI opaque d'une entité de l'environnement : `…/data/environment/<uuid>`.

    L'IRI ne dit rien de la source (une entité peut être décrite par plusieurs sources ; sa provenance est portée par
    `dcterms:source`). L'UUID (version 5) est calculé à partir de l'identifiant d'origine de l'élément (pour OSM, son
    IRI `https://www.openstreetmap.org/way/123`) : la même entité garde donc le même IRI d'une génération à l'autre,
    sans table de correspondance. Cet UUID ne doit jamais être réinterprété.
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
    """Ce que toutes les sources partagent pendant une génération."""
    vocabulary: Graph          # glossaire SKOS (GoT.ttl)
    generated_at: datetime     # instant de la génération, avec fuseau horaire
    modelet_dir: Path


class Source(ABC):
    """Une source de données qui alimente un graphe nommé de l'environnement."""

    #: identifiant court, utilisé dans les IRI et les noms de fichiers
    id: str
    #: famille du graphe : 'environment' (carte, contexte)…
    family: str = 'environment'
    title: dict[str, str]
    description: dict[str, str]
    license: URIRef
    rights_holder: str
    #: fréquence de mise à jour (vocabulaire « frequency » de l'UE) : NEVER pour un instantané figé
    periodicity: URIRef = freq.NEVER
    #: données simulées (temporaires) plutôt que mesurées
    synthetic: bool = False

    @property
    def dataset(self) -> URIRef:
        """Le jeu de données de la source (dcat:Dataset), décrit dans le graphe des métadonnées."""
        return datasets[self.id]

    @property
    def graph(self) -> URIRef:
        """Le graphe nommé où vont ses triplets : un seul par famille (`…/graph/environment`), le seul requêté."""
        return URIRef(GRAPH + self.family)

    @abstractmethod
    def load(self, context: BuildContext) -> Any:
        """Charge les données brutes (fichier, appel d'API…)."""

    @abstractmethod
    def build(self, raw: Any, context: BuildContext) -> Graph:
        """Traduit les données brutes en triplets PIIRRITE."""

    def distribution(self, g: Graph) -> URIRef | None:
        """Décrit d'où viennent les données brutes ; renvoie le nœud de la distribution."""
        return None

    def extra_metadata(self, raw: Any, g: Graph) -> None:
        """Métadonnées propres à la source (ex. date de dernière édition OSM)."""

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
    """Une source figée dans un fichier, conservé avec le modelet (`scripts/data/`)."""

    #: chemin relatif au modelet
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
        """Lit le fichier."""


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

    # Conversion du rayon en degrés
    # 1 degré de latitude ≈ 111320 mètres
    radius_lat = radius / 111320
    radius_lon = radius / (111320 * math.cos(math.radians(lat)))

    points = []
    for i in range(num_points):
        angle = 2 * math.pi * i / num_points
        point_lat = lat + radius_lat * math.sin(angle)
        point_lon = lon + radius_lon * math.cos(angle)
        points.append(f"{point_lon} {point_lat}")

    # Fermer le polygone (répéter le premier point)
    points.append(points[0])

    return f"POLYGON(({', '.join(points)}))"


def point_to_polygon_wkt(lat: str, lon: str, shape: dict[str, str | int]) -> str:
    if shape['shape'] == 'circle':
        return circle_to_polygon_wkt(f"CIRCLE({lat},{lon},{shape['radius']})")

    return ''


def utc_now() -> datetime:
    return datetime.now(timezone.utc).astimezone()
