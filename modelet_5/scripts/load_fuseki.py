"""Charge PIIRRITE dans le jeu de données Fuseki `/PIIRRITE` de la VM opaline (sous-étape 2.10).

Le jeu de données est **vidé** (`DROP ALL`) puis rechargé depuis les fichiers du modelet 5 :
  TBox.ttl   -> graphe http://piirrite.univ-lyon1.fr/ontology/core
  GoT.ttl    -> graphe http://piirrite.univ-lyon1.fr/vocabulary
  ABox.trig  -> ses graphes nommés (…/graph/environment, …/graph/metadata)
Les graphes …/graph/rules et …/graph/profiles ne sont pas encore écrits (étapes 3 et 4) : ils restent vides.

Le résultat est vérifié en rejouant les mêmes requêtes de comptage sur Fuseki et sur une copie locale des fichiers
(pyoxigraph) : triplets par graphe, et littéraux xsd:dateTimeStamp conservés. Code de sortie 1 au moindre écart.

Le mot de passe est demandé au lancement, sans écho ; il n'est ni affiché ni écrit nulle part. Compte par défaut :
piirrite_admin (seul compte autorisé à écrire par le Graph Store Protocol). Prérequis : VPN ou réseau de
l'université, et le certificat auto-signé de la VM, épinglé (le même que celui d'OPALE).

Pas de sauvegarde ici : celle de chaque soir (21 h, script /usr/local/bin/backup-fuseki.sh, copiée sur Nextcloud)
en tient lieu tant que le KG n'a pas changé depuis ; sinon, lancer d'abord `sudo /usr/local/bin/backup-fuseki.sh`
sur la VM.

Usage, depuis la racine du dépôt :
  python -m modelet_5.scripts.load_fuseki --ca <certificat épinglé de la VM> [--user piirrite_admin] [--url …]
"""
import argparse
import base64
import csv
import getpass
import io
import re
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import pyoxigraph as ox

from utilities.utilities import get_current_path

MODELET = Path(get_current_path()).parent
BASE = 'http://piirrite.univ-lyon1.fr/'
TURTLE_GRAPHS = {BASE + 'ontology/core': MODELET / 'TBox.ttl', BASE + 'vocabulary': MODELET / 'GoT.ttl'}
TRIG = MODELET / 'ABox.trig'

COUNT_BY_GRAPH = ('SELECT ?g (COUNT(*) AS ?n) WHERE { { GRAPH ?g { ?s ?p ?o } } UNION { ?s ?p ?o } } '
                  'GROUP BY ?g ORDER BY ?g')
CHECKS = {
    'littéraux xsd:dateTimeStamp': 'SELECT (COUNT(*) AS ?n) WHERE { GRAPH ?g { ?s ?p ?o } '
                                   'FILTER (DATATYPE(?o) = <http://www.w3.org/2001/XMLSchema#dateTimeStamp>) }',
    'littéraux geo:wktLiteral': 'SELECT (COUNT(*) AS ?n) WHERE { GRAPH ?g { ?s ?p ?o } '
                                'FILTER (DATATYPE(?o) = <http://www.opengis.net/ont/geosparql#wktLiteral>) }',
}


def count_datetimestamps() -> str:
    """Littéraux xsd:dateTimeStamp des fichiers, comptés dans le texte : pyoxigraph les retype en xsd:dateTime au
    chargement (constaté le 2026-11-16), si bien que la copie locale ne peut pas servir de référence pour ce contrôle."""
    literal = re.compile(r'"\^\^(?:xsd:dateTimeStamp|<http://www\.w3\.org/2001/XMLSchema#dateTimeStamp>)')
    paths = [*TURTLE_GRAPHS.values(), TRIG]
    return str(sum(len(literal.findall(path.read_text(encoding='utf-8'))) for path in paths))


def local_store() -> ox.Store:
    store = ox.Store()
    for graph, path in TURTLE_GRAPHS.items():
        store.bulk_load(path=str(path), format=ox.RdfFormat.TURTLE, to_graph=ox.NamedNode(graph))
    store.bulk_load(path=str(TRIG), format=ox.RdfFormat.TRIG)
    return store


def local_rows(store: ox.Store, sparql: str) -> list[tuple[str, str]]:
    results = store.query(sparql)
    has_graph = 'g' in [v.value for v in results.variables]
    rows = []
    for solution in results:
        g = solution['g'] if has_graph else None
        rows.append((g.value if g is not None else '', solution['n'].value))
    return rows


class Fuseki:
    def __init__(self, url: str, user: str, password: str, ca: Path):
        self.url = url.rstrip('/')
        self.auth = 'Basic ' + base64.b64encode(f'{user}:{password}'.encode('utf-8')).decode('ascii')
        self.ssl = ssl.create_default_context(cafile=str(ca))
        # Python 3.13 exige par défaut un certificat X.509 « strict » ; le certificat auto-signé de la VM, épinglé,
        # ne l'est pas. La vérification de la chaîne (ce certificat seul) et du nom d'hôte reste entière.
        if hasattr(ssl, 'VERIFY_X509_STRICT'):
            self.ssl.verify_flags &= ~ssl.VERIFY_X509_STRICT

    def call(self, method: str, path: str, body: bytes | None = None, content_type: str | None = None,
             accept: str | None = None, params: dict | None = None) -> bytes:
        url = self.url + path + ('?' + urllib.parse.urlencode(params) if params else '')
        request = urllib.request.Request(url, data=body, method=method)
        request.add_header('Authorization', self.auth)
        if content_type:
            request.add_header('Content-Type', content_type)
        if accept:
            request.add_header('Accept', accept)
        try:
            with urllib.request.urlopen(request, context=self.ssl, timeout=900) as response:
                return response.read()
        except urllib.error.HTTPError as error:
            detail = error.read().decode('utf-8', 'replace').strip()[:300]
            raise SystemExit(f'Fuseki : HTTP {error.code} sur {method} {path} : {detail}')
        except urllib.error.URLError as error:
            raise SystemExit(f'Fuseki injoignable ({self.url}) : {error.reason}')

    def rows(self, sparql: str) -> list[tuple[str, str]]:
        body = self.call('POST', '/query', urllib.parse.urlencode({'query': sparql}).encode('ascii'),
                         'application/x-www-form-urlencoded', 'text/csv')
        table = list(csv.DictReader(io.StringIO(body.decode('utf-8'))))
        return [(row.get('g', ''), row['n']) for row in table]

    def update(self, sparql: str):
        self.call('POST', '/update', urllib.parse.urlencode({'update': sparql}).encode('ascii'),
                  'application/x-www-form-urlencoded')

    def upload(self, path: Path, content_type: str, graph: str | None = None):
        # PUT remplace un graphe ; POST d'un fichier TriG sur le jeu de données ajoute ses graphes nommés
        method, params = ('PUT', {'graph': graph}) if graph else ('POST', None)
        started = time.monotonic()
        self.call(method, '/data', path.read_bytes(), content_type, params=params)
        print(f'  {path.name:<10} -> {graph or "graphes nommés du fichier"} ({time.monotonic() - started:.0f} s)')


def show(title: str, rows: list[tuple[str, str]]):
    print(f'== {title}')
    if not rows:
        print('  (vide)')
    for graph, n in rows:
        print(f'  {int(n):>9}  {graph or "(graphe par défaut)"}')


def main():
    parser = argparse.ArgumentParser(description='Vide puis charge PIIRRITE dans Fuseki (sous-étape 2.10).')
    parser.add_argument('--ca', type=Path, required=True, help='certificat auto-signé épinglé de la VM')
    parser.add_argument('--user', default='piirrite_admin')
    parser.add_argument('--url', default='https://opaline.liris.cnrs.fr/fuseki/PIIRRITE')
    args = parser.parse_args()
    if not args.ca.is_file():
        raise SystemExit(f'certificat introuvable : {args.ca}')

    print('Lecture des fichiers locaux…')
    store = local_store()
    expected = local_rows(store, COUNT_BY_GRAPH)
    expected_checks = {name: local_rows(store, q) for name, q in CHECKS.items()}
    expected_checks['littéraux xsd:dateTimeStamp'] = [('', count_datetimestamps())]
    show('Attendu (fichiers locaux)', expected)

    fuseki = Fuseki(args.url, args.user, getpass.getpass(f'Mot de passe Fuseki du compte {args.user} : '), args.ca)
    show(f'Fuseki avant chargement ({args.url})', fuseki.rows(COUNT_BY_GRAPH))

    if input('Vider tout le jeu de données /PIIRRITE puis le recharger ? Taper OUI : ').strip() != 'OUI':
        raise SystemExit('Abandon : rien n’a été modifié.')

    print('== Chargement')
    fuseki.update('DROP ALL')
    print('  DROP ALL fait')
    for graph, path in TURTLE_GRAPHS.items():
        fuseki.upload(path, 'text/turtle', graph)
    fuseki.upload(TRIG, 'application/trig')

    actual = fuseki.rows(COUNT_BY_GRAPH)
    show('Fuseki après chargement', actual)
    ok = sorted(actual) == sorted(expected)
    print(f'  triplets par graphe : {"identiques aux fichiers" if ok else "ÉCART avec les fichiers"}')
    for name, query in CHECKS.items():
        got, want = fuseki.rows(query), expected_checks[name]
        same = got == want
        ok &= same
        print(f'  {name} : Fuseki {got[0][1]}, fichiers {want[0][1]}{"" if same else "  <- ÉCART"}')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
