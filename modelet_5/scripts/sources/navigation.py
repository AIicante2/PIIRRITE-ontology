"""Graphe de navigation (sous-étape 2.6, D1) : le graphe de routage vit dans le KG de l'environnement.

Arêtes : des `piirrite:NavigablePath` dont la ligne WKT commence et finit sur une jonction (la longueur, poids du
plus court chemin contraint, se calcule à la volée à partir de cette géométrie). Elles ne sont pas orientées ; leur
sens de référence est celui de la ligne (premier → dernier point).
  - **Tronçons** : chaque chemin OSM est découpé à ses jonctions ; il disparaît au profit de ses tronçons, qui
    reçoivent chacun une copie de ses valeurs (décision du 2026-11-11) et `dcterms:source` vers la way OSM.
  - **Liaisons déduites** (décision du 2026-11-11 : synthétiser, et corriger OSM au fil de l'eau) : les données OSM
    du campus relient rarement l'intérieur à l'extérieur et les étages entre eux. On ajoute donc :
      * pour une entrée (`entrance=*`), un segment vers le sommet de couloir le plus proche et un vers le sommet de
        chemin extérieur le plus proche, au même étage et à moins de `SNAP_ENTRANCE` mètres ;
      * pour un ascenseur ou une cage d'escalier dessinés en zone, un segment entre les sommets de couloir qui y
        entrent, d'un étage au suivant.
    Une liaison copie les valeurs de l'entité dont elle est déduite (`prov:wasDerivedFrom`) ; tout ce qui n'a pas pu
    être relié est listé pour être corrigé dans OSM.
Jonction : deux extrémités se touchent si elles ont **les mêmes coordonnées et un étage en commun** (sans étage
déclaré : rez-de-chaussée, 0). L'adjacence est matérialisée par `geo:sfTouches` (dans les deux sens).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import TYPE_CHECKING

import pyproj
from rdflib import URIRef
from shapely import wkt as shapely_wkt
from shapely.geometry import Point
from shapely.ops import transform
from shapely.strtree import STRtree

from .base import entity_iri

if TYPE_CHECKING:
    from .osm import Entity

#: distance maximale entre une entrée et le sommet de chemin auquel on la relie (mètres)
SNAP_ENTRANCE = 5.0
#: marge autour d'un ascenseur ou d'une cage d'escalier pour y chercher les sommets de couloir (mètres)
SNAP_VERTICAL = 1.0
GROUND = frozenset({Decimal(0)})

projection = pyproj.Transformer.from_crs(pyproj.CRS('EPSG:4326'), pyproj.CRS('EPSG:2154'), always_xy=True).transform


def declared_levels(tags: dict[str, str]) -> frozenset[Decimal]:
    out = set()
    for part in tags.get('level', '').split(';'):
        try:
            out.add(Decimal(part.strip().replace(',', '.')).normalize())
        except InvalidOperation:
            pass
    return frozenset(out)


def levels_or_ground(tags: dict[str, str]) -> frozenset[Decimal]:
    return declared_levels(tags) or GROUND


def fmt(level: Decimal) -> str:
    return format(level.normalize(), 'f')


def is_indoor(tags: dict[str, str]) -> bool:
    return tags.get('highway') == 'corridor' or 'indoor' in tags


def canonical(vertex: str) -> str:
    """« x y » sous une forme unique : osm2rdf écrit la même position `4.867810` dans le WKT d'un nœud et `4.86781`
    dans celui d'une ligne, et les sommets servent de clés (jonctions, entrées posées sur un chemin, adjacence)."""
    return ' '.join(format(Decimal(c).normalize(), 'f') for c in vertex.split())


def vertices(geometry_as_wkt: str) -> list[str]:
    """Les sommets d'un POINT ou d'une LINESTRING, en chaînes « x y » canoniques (même valeur, même texte)."""
    body = geometry_as_wkt[geometry_as_wkt.index('(') + 1:geometry_as_wkt.rindex(')')]
    return [canonical(p.strip()) for p in body.split(',')]


def projected(coord: str) -> Point:
    x, y = coord.split()
    return transform(projection, Point(float(x), float(y)))


@dataclass
class Edge:
    iri: URIRef
    coords: list[str]
    start_levels: frozenset[Decimal]
    end_levels: frozenset[Decimal]
    source: 'Entity'                      # la way découpée, ou l'entité dont la liaison est déduite
    kind: str                             # 'tronçon', 'entrée', 'ascenseur', 'escalier'
    detail: str                           # côté (entrée) ou étages (ascenseur, escalier) ; vide pour un tronçon
    tags: list[tuple[str, str]]           # étiquettes dont les valeurs sont copiées sur l'arête
    touches: set[URIRef] = field(default_factory=set)

    @property
    def wkt(self) -> str:
        return f"LINESTRING({','.join(self.coords)})"

    @property
    def levels(self) -> frozenset[Decimal]:
        return self.start_levels | self.end_levels


@dataclass
class Network:
    edges: list[Edge]
    segments_of: dict[URIRef, list[Edge]]           # IRI de l'entité « way » → ses tronçons
    to_fix: list[tuple['Entity', str]]               # (entité OSM, problème) : à corriger dans OSM
    stats: Counter


def with_levels(tags: list[tuple[str, str]], levels: frozenset[Decimal]) -> list[tuple[str, str]]:
    return [(k, v) for k, v in tags if k != 'level'] + [('level', ';'.join(fmt(l) for l in sorted(levels)))]


def build_network(paths: list['Entity'], points: list['Entity'], areas: list['Entity']) -> Network:
    stats: Counter = Counter()
    to_fix: list[tuple['Entity', str]] = []
    ways = []                                         # (entité, sommets, étages, intérieur)
    for e in paths:
        t = dict(e.tags)
        ways.append((e, vertices(e.wkt), levels_or_ground(t), is_indoor(t)))

    # 1. Jonctions d'origine : un sommet partagé avec un autre chemin qui a un étage en commun, ou par lequel le
    #    chemin repasse lui-même (boucle en lasso)
    cuts: dict[int, set[int]] = defaultdict(set)
    at: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for w, (_, c, _, _) in enumerate(ways):
        for i, pt in enumerate(c):
            at[pt].append((w, i))
    for occ in at.values():
        for w, i in occ:
            if any((w2 != w and ways[w][2] & ways[w2][2]) or (w2 == w and i2 != i) for w2, i2 in occ):
                cuts[w].add(i)

    # 2. Liaisons déduites, ancrées sur des sommets existants (qui deviennent des jonctions)
    vpts, vref = [], []
    for w, (_, c, _, _) in enumerate(ways):
        for i, pt in enumerate(c):
            vpts.append(projected(pt))
            vref.append((w, i))
    tree = STRtree(vpts)

    def nearest(p: Point, levels: frozenset, want_indoor: bool, radius: float):
        best = None
        for k in tree.query(p.buffer(radius)):
            w, i = vref[k]
            if ways[w][3] == want_indoor and ways[w][2] & levels:
                d = p.distance(vpts[k])
                if d <= radius and (best is None or d < best[0]):
                    best = (d, w, i)
        return best

    links: list[tuple[list[str], frozenset, frozenset, 'Entity', str, str]] = []
    for e in points:
        t = dict(e.tags)
        if t.get('entrance', 'no') == 'no':
            continue
        c = vertices(e.wkt)[0]
        p, lv = projected(c), levels_or_ground(t)
        sides = []
        for want_indoor, side in ((True, 'intérieur'), (False, 'extérieur')):
            hit = nearest(p, lv, want_indoor, SNAP_ENTRANCE)
            if hit is None:
                to_fix.append((e, f'entrée sans chemin {side} à moins de {SNAP_ENTRANCE:g} m au même étage'))
                continue
            _, w, i = hit
            cuts[w].add(i)
            sides.append(side)
            anchor = ways[w][1][i]
            if anchor != c:                           # sinon l'entrée est déjà sur le chemin
                links.append(([c, anchor], lv, ways[w][2] & lv, e, 'entrée', side))
        stats[f"entrées reliées : {' et '.join(sides) or 'aucun côté'}"] += 1

    for a in areas:
        t = dict(a.tags)
        kind = 'ascenseur' if t.get('highway') == 'elevator' else 'escalier' if t.get('indoor') == 'stairs' else None
        if kind is None:
            continue
        poly = transform(projection, shapely_wkt.loads(a.wkt))
        zone, centre, wanted = poly.buffer(SNAP_VERTICAL), poly.centroid, declared_levels(t)
        best: dict[Decimal, tuple[float, int, int]] = {}
        for k in tree.query(zone):
            w, i = vref[k]
            if not ways[w][3] or not zone.contains(vpts[k]):
                continue
            d = centre.distance(vpts[k])
            for level in ways[w][2]:
                if (not wanted or level in wanted) and (level not in best or d < best[level][0]):
                    best[level] = (d, w, i)
        levels = sorted(best)
        if len(levels) < 2:
            to_fix.append((a, f'{kind} : couloirs trouvés à {len(levels)} étage(s) seulement'))
            stats[f'{kind}s (zones) non reliés'] += 1
            continue
        stats[f'{kind}s (zones) reliés'] += 1
        if wanted - set(levels):
            to_fix.append((a, f'{kind} : aucun couloir aux étages ' + ', '.join(fmt(l) for l in sorted(wanted - set(levels)))))
        for l1, l2 in zip(levels, levels[1:]):
            (_, w1, i1), (_, w2, i2) = best[l1], best[l2]
            cuts[w1].add(i1)
            cuts[w2].add(i2)
            links.append(([ways[w1][1][i1], ways[w2][1][i2]], frozenset({l1}), frozenset({l2}), a, kind,
                          f'{fmt(l1)}→{fmt(l2)}'))
    elevator_points = sum(1 for e in points if dict(e.tags).get('highway') == 'elevator')
    if elevator_points:
        stats['ascenseurs (points) non reliés : sans étages ni couloirs à relier'] += elevator_points

    # 3. Découpage en tronçons
    edges: list[Edge] = []
    segments_of: dict[URIRef, list[Edge]] = {}
    for w, (e, c, lv, _) in enumerate(ways):
        idx = sorted({0, len(c) - 1} | {i for i in cuts[w] if 0 < i < len(c) - 1})
        segs = [Edge(entity_iri(f'{e.element}#segment={i}-{j}'), c[i:j + 1], lv, lv, e, 'tronçon', '', e.tags)
                for i, j in zip(idx, idx[1:])]
        if len(segs) > 1:
            stats['chemins OSM découpés'] += 1
        segments_of[e.iri] = segs
        edges += segs
    stats['tronçons'] = sum(len(s) for s in segments_of.values())
    for coords, start, end, src, kind, detail in links:
        tags = with_levels(src.tags, start | end)
        if kind in ('ascenseur', 'escalier') and 'indoor' not in dict(tags):
            # une liaison verticale ne relie que des couloirs intérieurs (étape 2) : elle est intérieure, même quand la
            # zone OSM de l'ascenseur ne le dit pas (OSM n'a rien de sacré) ; une valeur explicite, même `no`, est gardée
            tags = tags + [('indoor', 'yes')]
            stats[f'liaisons déduites ({kind}) sans indoor : indoor=yes ajouté'] += 1
        edges.append(Edge(entity_iri(f'{src.element}#link={kind}:{detail}'), coords, start, end, src, kind, detail, tags))
        stats[f'liaisons déduites ({kind})'] += 1

    # 4. Adjacence : mêmes coordonnées et un étage en commun
    ends: dict[str, list[tuple[Edge, frozenset]]] = defaultdict(list)
    for ed in edges:
        ends[ed.coords[0]].append((ed, ed.start_levels))
        ends[ed.coords[-1]].append((ed, ed.end_levels))
    for occ in ends.values():
        for a_, la in occ:
            for b_, lb in occ:
                if a_ is not b_ and la & lb:
                    a_.touches.add(b_.iri)

    # 5. Composantes connexes
    parent = {ed.iri: ed.iri for ed in edges}

    def find(x: URIRef) -> URIRef:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for ed in edges:
        for o in ed.touches:
            parent[find(ed.iri)] = find(o)
    sizes = sorted(Counter(find(ed.iri) for ed in edges).values(), reverse=True)
    stats['composantes connexes'] = len(sizes)
    stats['arêtes de la composante principale'] = sizes[0] if sizes else 0
    stats['îlots d\'une seule arête'] = sum(1 for s in sizes if s == 1)
    return Network(edges, segments_of, to_fix, stats)
