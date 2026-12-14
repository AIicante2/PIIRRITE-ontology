"""Navigation graph: the routing graph lives in the environment KG.

Edges: `piirrite:NavigablePath`s whose WKT line starts and ends on a junction. Their length and their equivalent length
(weight of the shortest path under requirements, to which the cost is proportional) are written on them, see `lengths`.
They are not directed; their reference direction is the one of the line (first → last point),
from the lower to the upper level for a connection between two levels (its two ends often have the same coordinates).
  - **Segments**: each OSM way is cut at its junctions; it disappears in favour of its segments, which each receive a
    copy of its values and a `dcterms:source` to the OSM way.
  - **Derived connections** (synthesise them, and fix OSM along the way): the OSM data of the campus seldom connects
    indoors with outdoors, or levels with each other. We therefore add:
      * for an entrance (`entrance=*`), one segment to the nearest corridor vertex and one to the nearest outdoor path
        vertex, on the same level and within `SNAP_ENTRANCE` metres;
      * for an elevator or a stairwell drawn as an area, one segment between the corridor vertices that enter it: from
        one level to the next for a stairwell, between every two levels for an elevator (a ride is a single edge, so
        that its wait is counted once, see `lengths`).
    A connection copies the values of the entity it is derived from (`prov:wasDerivedFrom`); everything that could
    not be connected is listed, to be fixed in OSM.
Junction: two ends touch if they have **the same coordinates and a level in common** (no declared level: ground
floor, 0). Adjacency is materialised by `geo:sfTouches` (both ways).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from itertools import combinations
from typing import TYPE_CHECKING

import pyproj
from rdflib import URIRef
from shapely import wkt as shapely_wkt
from shapely.geometry import Point
from shapely.ops import transform
from shapely.strtree import STRtree

from .base import entity_iri
from .lengths import DEFAULT_STEPS, Lengths, elevator, flat, staircase

if TYPE_CHECKING:
    from .osm import Entity

#: maximum distance between an entrance and the path vertex it is connected to (metres)
SNAP_ENTRANCE = 5.0
#: margin around an elevator or a stairwell in which to look for corridor vertices (metres)
SNAP_VERTICAL = 1.0
GROUND = frozenset({Decimal(0)})
#: words used, when the IRIs were first minted, in the origin string of derived connections
#: (`<element>#link=<kind>:<detail>`). Frozen, like `base.ENTITY_UUID_NAMESPACE`, so that the opaque IRIs of these
#: edges stay stable from one generation to the next. Never change them.
IRI_WORDS = {'entrance': 'entrée', 'elevator': 'ascenseur', 'stairs': 'escalier',
             'indoor': 'intérieur', 'outdoor': 'extérieur'}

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
    """"x y" in a single form: osm2rdf writes the same position `4.867810` in the WKT of a node and `4.86781` in that
    of a line, and vertices are used as keys (junctions, entrances lying on a path, adjacency)."""
    return ' '.join(format(Decimal(c).normalize(), 'f') for c in vertex.split())


def vertices(geometry_as_wkt: str) -> list[str]:
    """The vertices of a POINT or a LINESTRING, as canonical "x y" strings (same value, same text)."""
    body = geometry_as_wkt[geometry_as_wkt.index('(') + 1:geometry_as_wkt.rindex(')')]
    return [canonical(p.strip()) for p in body.split(',')]


def projected(coord: str) -> Point:
    x, y = coord.split()
    return transform(projection, Point(float(x), float(y)))


def plan_length(coords: list[str]) -> float:
    points = [projected(c) for c in coords]
    return sum(a.distance(b) for a, b in zip(points, points[1:]))


def step_count(tags: dict[str, str]) -> int | None:
    text = tags.get('step_count', '').strip()
    return int(text) if text.isdecimal() and int(text) > 0 else None


@dataclass
class Edge:
    iri: URIRef
    coords: list[str]
    start_levels: frozenset[Decimal]
    end_levels: frozenset[Decimal]
    source: 'Entity'                      # the way that was cut, or the entity the connection is derived from
    kind: str                             # 'segment', 'entrance', 'elevator', 'stairs'
    detail: str                           # side (entrance) or levels (elevator, stairs); empty for a segment
    tags: list[tuple[str, str]]           # tags whose values are copied onto the edge
    way_share: float = 1.0                # share of its OSM way (a piece of a staircase has a share of its steps)
    touches: set[URIRef] = field(default_factory=set)

    @property
    def wkt(self) -> str:
        return f"LINESTRING({','.join(self.coords)})"

    @property
    def levels(self) -> frozenset[Decimal]:
        return self.start_levels | self.end_levels

    @property
    def lengths(self) -> Lengths:
        plan, tags = plan_length(self.coords), dict(self.tags)
        steps = step_count(tags)
        if self.kind in ('elevator', 'stairs'):
            storeys = float(max(self.levels) - min(self.levels))
            return elevator(plan, storeys) if self.kind == 'elevator' else staircase(plan, storeys, steps)
        if self.kind == 'segment' and tags.get('highway') == 'steps':
            return staircase(plan, steps=(steps or DEFAULT_STEPS) * self.way_share)
        return flat(plan)


@dataclass
class Network:
    edges: list[Edge]
    segments_of: dict[URIRef, list[Edge]]           # IRI of the "way" entity → its segments
    to_fix: list[tuple['Entity', str]]               # (OSM entity, problem): to be fixed in OSM
    stats: Counter


def with_levels(tags: list[tuple[str, str]], levels: frozenset[Decimal]) -> list[tuple[str, str]]:
    return [(k, v) for k, v in tags if k != 'level'] + [('level', ';'.join(fmt(l) for l in sorted(levels)))]


def build_network(paths: list['Entity'], points: list['Entity'], areas: list['Entity']) -> Network:
    stats: Counter = Counter()
    to_fix: list[tuple['Entity', str]] = []
    ways = []                                         # (entity, vertices, levels, indoor)
    for e in paths:
        t = dict(e.tags)
        ways.append((e, vertices(e.wkt), levels_or_ground(t), is_indoor(t)))

    # 1. Original junctions: a vertex shared with another way that has a level in common, or that the way itself goes
    #    through again (lasso loop)
    cuts: dict[int, set[int]] = defaultdict(set)
    at: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for w, (_, c, _, _) in enumerate(ways):
        for i, pt in enumerate(c):
            at[pt].append((w, i))
    for occ in at.values():
        for w, i in occ:
            if any((w2 != w and ways[w][2] & ways[w2][2]) or (w2 == w and i2 != i) for w2, i2 in occ):
                cuts[w].add(i)

    # 2. Derived connections, anchored on existing vertices (which become junctions)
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
        for want_indoor, side in ((True, 'indoor'), (False, 'outdoor')):
            hit = nearest(p, lv, want_indoor, SNAP_ENTRANCE)
            if hit is None:
                to_fix.append((e, f'entrance without an {side} path within {SNAP_ENTRANCE:g} m on the same level'))
                continue
            _, w, i = hit
            cuts[w].add(i)
            sides.append(side)
            anchor = ways[w][1][i]
            if anchor != c:                           # otherwise the entrance already lies on the path
                links.append(([c, anchor], lv, ways[w][2] & lv, e, 'entrance', side))
        stats[f"entrances connected: {' and '.join(sides) or 'no side'}"] += 1

    for a in areas:
        t = dict(a.tags)
        kind = 'elevator' if t.get('highway') == 'elevator' else 'stairs' if t.get('indoor') == 'stairs' else None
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
            to_fix.append((a, f'{kind}: corridors found on {len(levels)} level(s) only'))
            stats[f'{kind} (areas) not connected'] += 1
            continue
        stats[f'{kind} (areas) connected'] += 1
        if wanted - set(levels):
            to_fix.append((a, f'{kind}: no corridor on levels ' + ', '.join(fmt(l) for l in sorted(wanted - set(levels)))))
        for l1, l2 in combinations(levels, 2) if kind == 'elevator' else zip(levels, levels[1:]):
            (_, w1, i1), (_, w2, i2) = best[l1], best[l2]
            cuts[w1].add(i1)
            cuts[w2].add(i2)
            links.append(([ways[w1][1][i1], ways[w2][1][i2]], frozenset({l1}), frozenset({l2}), a, kind,
                          f'{fmt(l1)}→{fmt(l2)}'))
    elevator_points = sum(1 for e in points if dict(e.tags).get('highway') == 'elevator')
    if elevator_points:
        stats['elevators (points) not connected: no levels or corridors to connect'] += elevator_points

    # 3. Cutting into segments
    edges: list[Edge] = []
    segments_of: dict[URIRef, list[Edge]] = {}
    for w, (e, c, lv, _) in enumerate(ways):
        idx = sorted({0, len(c) - 1} | {i for i in cuts[w] if 0 < i < len(c) - 1})
        segs = [Edge(entity_iri(f'{e.element}#segment={i}-{j}'), c[i:j + 1], lv, lv, e, 'segment', '', e.tags)
                for i, j in zip(idx, idx[1:])]
        if len(segs) > 1 and dict(e.tags).get('highway') == 'steps':
            plans = [plan_length(s.coords) for s in segs]
            for s, plan in zip(segs, plans):
                s.way_share = plan / sum(plans)
        if len(segs) > 1:
            stats['OSM ways cut'] += 1
        segments_of[e.iri] = segs
        edges += segs
    stats['segments'] = sum(len(s) for s in segments_of.values())
    for coords, start, end, src, kind, detail in links:
        tags = with_levels(src.tags, start | end)
        if kind in ('elevator', 'stairs') and 'indoor' not in dict(tags):
            # a vertical connection only connects indoor corridors (step 2): it is indoors, even when the OSM area of
            # the elevator does not say so (OSM is not sacred); an explicit value, even `no`, is kept
            tags = tags + [('indoor', 'yes')]
            stats[f'derived connections ({kind}) without indoor: indoor=yes added'] += 1
        origin = f'{src.element}#link={IRI_WORDS[kind]}:{IRI_WORDS.get(detail, detail)}'
        edges.append(Edge(entity_iri(origin), coords, start, end, src, kind, detail, tags))
        stats[f'derived connections ({kind})'] += 1

    # 4. Adjacency: same coordinates and a level in common
    ends: dict[str, list[tuple[Edge, frozenset]]] = defaultdict(list)
    for ed in edges:
        ends[ed.coords[0]].append((ed, ed.start_levels))
        ends[ed.coords[-1]].append((ed, ed.end_levels))
    for occ in ends.values():
        for a_, la in occ:
            for b_, lb in occ:
                if a_ is not b_ and la & lb:
                    a_.touches.add(b_.iri)

    # 5. Connected components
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
    stats['connected components'] = len(sizes)
    stats['edges of the main component'] = sizes[0] if sizes else 0
    stats['single-edge islands'] = sum(1 for s in sizes if s == 1)
    return Network(edges, segments_of, to_fix, stats)
