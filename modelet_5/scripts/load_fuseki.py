"""Loads PIIRRITE into the Fuseki dataset `/PIIRRITE` of the opaline VM.

Only the graphs that this script loads are **replaced**; the others are never touched:
  TBox.ttl   -> graph https://w3id.org/piirrite/core
  GoT.ttl    -> graph https://w3id.org/piirrite/vocabulary
  ABox.trig  -> its named graphs (…/graph/environment, …/graph/metadata today), read from the file
  the default graph, emptied (nobody writes to it: no unionDefaultGraph)
The graphs …/graph/rules and …/graph/profiles are written by the OPALE application: the script keeps them, and
refuses to run if the files of the modelet contain one of them.

The replaced graphs are deleted in a single SPARQL Update request (`DROP SILENT GRAPH` per graph), then reloaded
through the Graph Store Protocol.

The result is checked by running the same counting queries on Fuseki and on a local copy of the files (pyoxigraph):
triples per replaced graph, and preserved xsd:dateTimeStamp literals. The kept graphs are also checked to have the
same number of triples before and after. Exit code 1 at the slightest difference.

`--dry-run` does not call Fuseki: it shows the graphs that would be replaced and the deletion request.

The password is asked for at launch, without echo; it is never shown or written anywhere. Default account:
piirrite_admin (the only account allowed to write through the Graph Store Protocol). Prerequisites: VPN or university
network, and the pinned self-signed certificate of the VM (the same as OPALE's).

No backup here: the nightly one (9 pm, script /usr/local/bin/backup-fuseki.sh, copied to Nextcloud) stands in for it
as long as the KG has not changed since; otherwise, first run `sudo /usr/local/bin/backup-fuseki.sh` on the VM.

Usage, from the root of the repository:
  python -m modelet_5.scripts.load_fuseki --ca <pinned certificate of the VM> [--user piirrite_admin] [--url …]
  python -m modelet_5.scripts.load_fuseki --dry-run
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
BASE = 'https://w3id.org/piirrite/'
TURTLE_GRAPHS = {BASE + 'core': MODELET / 'TBox.ttl', BASE + 'vocabulary': MODELET / 'GoT.ttl'}
TRIG = MODELET / 'ABox.trig'
# Graphs written by OPALE (PHP): this script never deletes or writes them.
PROTECTED = (BASE + 'graph/rules', BASE + 'graph/profiles')

COUNT_BY_GRAPH = ('SELECT ?g (COUNT(*) AS ?n) WHERE { { GRAPH ?g { ?s ?p ?o } } UNION { ?s ?p ?o } } '
                  'GROUP BY ?g ORDER BY ?g')
DATATYPES = {
    'xsd:dateTimeStamp literals': 'http://www.w3.org/2001/XMLSchema#dateTimeStamp',
    'geo:wktLiteral literals': 'http://www.opengis.net/ont/geosparql#wktLiteral',
}


def count_datatype(datatype: str, graphs: list[str]) -> str:
    """Literals of a given datatype, counted in the replaced graphs only (the graphs of OPALE are not part of the
    comparison with the files)."""
    values = ' '.join(f'<{g}>' for g in graphs)
    return (f'SELECT (COUNT(*) AS ?n) WHERE {{ VALUES ?g {{ {values} }} GRAPH ?g {{ ?s ?p ?o }} '
            f'FILTER (DATATYPE(?o) = <{datatype}>) }}')


def drop_update(graphs: list[str]) -> str:
    """A single request, hence a single Fuseki transaction: either all the replaced graphs are deleted, or none."""
    return ' ;\n'.join(['DROP SILENT DEFAULT', *(f'DROP SILENT GRAPH <{g}>' for g in graphs)])


def count_datetimestamps() -> str:
    """xsd:dateTimeStamp literals of the files, counted in the text: pyoxigraph retypes them as xsd:dateTime when
    loading, so the local copy cannot serve as a reference for this check."""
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
        # Python 3.13 requires a "strict" X.509 certificate by default; the pinned self-signed certificate of the VM
        # is not. Verification of the chain (this certificate alone) and of the host name remains complete.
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
            raise SystemExit(f'Fuseki: HTTP {error.code} on {method} {path}: {detail}')
        except urllib.error.URLError as error:
            raise SystemExit(f'Fuseki unreachable ({self.url}): {error.reason}')

    def rows(self, sparql: str) -> list[tuple[str, str]]:
        body = self.call('POST', '/query', urllib.parse.urlencode({'query': sparql}).encode('ascii'),
                         'application/x-www-form-urlencoded', 'text/csv')
        table = list(csv.DictReader(io.StringIO(body.decode('utf-8'))))
        return [(row.get('g', ''), row['n']) for row in table]

    def update(self, sparql: str):
        self.call('POST', '/update', urllib.parse.urlencode({'update': sparql}).encode('ascii'),
                  'application/x-www-form-urlencoded')

    def upload(self, path: Path, content_type: str, graph: str | None = None):
        # PUT replaces a graph; POST of a TriG file on the dataset adds its named graphs
        method, params = ('PUT', {'graph': graph}) if graph else ('POST', None)
        started = time.monotonic()
        self.call(method, '/data', path.read_bytes(), content_type, params=params)
        print(f'  {path.name:<10} -> {graph or "named graphs of the file"} ({time.monotonic() - started:.0f} s)')


def show(title: str, rows: list[tuple[str, str]]):
    print(f'== {title}')
    if not rows:
        print('  (empty)')
    for graph, n in rows:
        print(f'  {int(n):>9}  {graph or "(default graph)"}')


def split(rows: list[tuple[str, str]], replaced: set[str]):
    """Splits the counts per graph into (replaced graphs, kept graphs). The default graph ('') is replaced."""
    mine = [row for row in rows if row[0] in replaced or row[0] == '']
    kept = [row for row in rows if row not in mine]
    return mine, kept


def main():
    parser = argparse.ArgumentParser(description='Replaces in Fuseki the PIIRRITE graphs loaded from the files of '
                                                 'modelet 5, without touching the graphs of OPALE.')
    parser.add_argument('--ca', type=Path, help='pinned self-signed certificate of the VM (required unless --dry-run)')
    parser.add_argument('--user', default='piirrite_admin')
    parser.add_argument('--url', default='https://opaline.liris.cnrs.fr/fuseki/PIIRRITE')
    parser.add_argument('--dry-run', action='store_true', help='does not call Fuseki; shows what would be done')
    args = parser.parse_args()
    if not args.dry_run and (args.ca is None or not args.ca.is_file()):
        raise SystemExit(f'certificate not found: {args.ca}')

    print('Reading the local files…')
    store = local_store()
    replaced = sorted({*TURTLE_GRAPHS, *(g.value for g in store.named_graphs())})
    forbidden = [g for g in replaced if g in PROTECTED]
    if forbidden:
        raise SystemExit(f'The files of the modelet contain a graph of OPALE, which this script must not write: '
                         f'{", ".join(forbidden)}. Aborted: nothing was changed.')
    expected = local_rows(store, COUNT_BY_GRAPH)
    expected_checks = {name: local_rows(store, count_datatype(dt, replaced)) for name, dt in DATATYPES.items()}
    expected_checks['xsd:dateTimeStamp literals'] = [('', count_datetimestamps())]
    show('Expected (local files)', expected)
    print('== Replaced graphs')
    for graph in ['(default graph)', *replaced]:
        print(f'  {graph}')
    if args.dry_run:
        print('== Deletion request (not sent)')
        print(drop_update(replaced))
        for name, want in expected_checks.items():
            print(f'  {name} expected: {want[0][1]}')
        return

    fuseki = Fuseki(args.url, args.user, getpass.getpass(f'Fuseki password of the account {args.user}: '), args.ca)
    before = fuseki.rows(COUNT_BY_GRAPH)
    show(f'Fuseki before loading ({args.url})', before)
    _, kept_before = split(before, set(replaced))
    show('Kept graphs (not touched)', kept_before)

    if input('Replace the graphs listed above? Type YES: ').strip() != 'YES':
        raise SystemExit('Aborted: nothing was changed.')

    print('== Loading')
    fuseki.update(drop_update(replaced))
    print(f'  {len(replaced)} graphs and the default graph deleted')
    for graph, path in TURTLE_GRAPHS.items():
        fuseki.upload(path, 'text/turtle', graph)
    fuseki.upload(TRIG, 'application/trig')

    actual, kept_after = split(fuseki.rows(COUNT_BY_GRAPH), set(replaced))
    show('Fuseki after loading (replaced graphs)', actual)
    ok = sorted(actual) == sorted(expected)
    print(f'  triples per graph: {"identical to the files" if ok else "DIFFERENT from the files"}')
    same_kept = sorted(kept_after) == sorted(kept_before)
    ok &= same_kept
    print(f'  kept graphs: {"unchanged" if same_kept else "CHANGED during loading"}')
    for name, datatype in DATATYPES.items():
        got, want = fuseki.rows(count_datatype(datatype, replaced)), expected_checks[name]
        same = got == want
        ok &= same
        print(f'  {name}: Fuseki {got[0][1]}, files {want[0][1]}{"" if same else "  <- DIFFERENCE"}')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
