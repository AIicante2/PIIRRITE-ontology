"""Regression tests of the real and equivalent lengths of the edges.

Run from the root of the repository: python -m unittest modelet_5.scripts.tests.test_lengths
"""
import unittest
from decimal import Decimal

from rdflib import Graph, Literal, URIRef

from modelet_5.scripts.sources.base import piirrite
from modelet_5.scripts.sources.lengths import Lengths, elevator, flat, ride_duration, staircase
from modelet_5.scripts.sources.navigation import build_network, plan_length
from modelet_5.scripts.sources.osm import Entity, write_lengths


def line(name: str, coords: str, **tags: str) -> Entity:
    iri = URIRef(f'http://example.org/{name}')
    return Entity(iri, piirrite.NavigablePath, f'LINESTRING({coords})', list(tags.items()), iri)


class LengthsTest(unittest.TestCase):

    def test_flat_path(self):
        self.assertEqual(flat(12.3), Lengths(12.3, 12.3))

    def test_drawn_staircase_counts_its_steps(self):
        found = staircase(4.0, steps=10)
        self.assertAlmostEqual(found.real, 4.0)
        self.assertAlmostEqual(found.equivalent, 5.6)          # 2 x 10 x 0.28

    def test_equivalent_never_shorter_than_real(self):
        self.assertEqual(staircase(15.0, steps=4), Lengths(15.0, 15.0))

    def test_unknown_steps(self):
        self.assertAlmostEqual(staircase(2.0).equivalent, 4.48)             # 8 steps by default
        self.assertAlmostEqual(staircase(0.0, storeys=1).equivalent, 11.2)  # 20 steps per storey
        self.assertAlmostEqual(staircase(0.0, storeys=1).real, 5.6)
        self.assertAlmostEqual(staircase(0.0, storeys=1, steps=24).equivalent, 13.44)

    def test_elevator_takes_the_duration_of_its_ride(self):
        self.assertAlmostEqual(elevator(1.0, 1).real, 3.2)
        # 25 (wait) + 4 (boarding) + 5.9 (doors) + 3.2 + 1.67 (car) + 0.5 (levelling) + 2.95 (doors) = 43.2 s
        self.assertAlmostEqual(ride_duration(3.2), 43.217, places=3)
        self.assertAlmostEqual(elevator(1.0, 1).equivalent, 47.54, places=2)
        self.assertAlmostEqual(ride_duration(9.6) - ride_duration(6.4), 3.2)      # one more storey: no more wait
        self.assertLess(ride_duration(1.6), ride_duration(3.2))                   # half a storey: no constant speed

    def test_elevator_has_one_edge_per_pair_of_levels(self):
        square = 'POLYGON((4.8700 45.7800,4.8701 45.7800,4.8701 45.7801,4.8700 45.7801,4.8700 45.7800))'
        for tag, expected in (({'highway': 'elevator'}, ['0→1', '0→2', '1→2']), ({'indoor': 'stairs'}, ['0→1', '1→2'])):
            iri = URIRef('http://example.org/shaft')
            shaft = Entity(iri, piirrite.AreaOfInterest, square, [*tag.items(), ('level', '0;1;2')], iri)
            corridors = [line(f'corridor{n}', f'4.87005 45.78005,4.8800 45.78{n}0', indoor='corridor', level=str(n))
                         for n in range(3)]
            links = [e for e in build_network(corridors, [], [shaft]).edges if e.kind in ('elevator', 'stairs')]
            self.assertEqual(sorted(e.detail for e in links), expected)
            self.assertTrue(all(max(e.start_levels) < min(e.end_levels) for e in links))   # from the lower level up

    def test_rounding_keeps_a_positive_length(self):
        self.assertEqual(flat(0.004).rounded(), (Decimal('0.01'), Decimal('0.01')))
        self.assertEqual(flat(3.14159).rounded(), (Decimal('3.14'), Decimal('3.14')))

    def test_cut_staircase_shares_its_steps(self):
        stairs = line('stairs', '4.8700 45.7800,4.8701 45.7800,4.8703 45.7800', highway='steps', step_count='200')
        path = line('path', '4.8701 45.7800,4.8701 45.7810', highway='footway')
        network = build_network([stairs, path], [], [])
        pieces = network.segments_of[stairs.iri]
        self.assertEqual(len(pieces), 2)
        self.assertAlmostEqual(sum(p.lengths.equivalent for p in pieces), 2 * 200 * 0.28, places=6)
        self.assertAlmostEqual(pieces[1].lengths.equivalent / pieces[0].lengths.equivalent, 2, places=2)
        footway = network.segments_of[path.iri][0]
        self.assertEqual(footway.lengths, flat(plan_length(footway.coords)))

    def test_lengths_are_written_as_plain_decimals(self):
        stairs = line('stairs', '4.8700 45.7800,4.8701 45.7800', highway='steps', step_count='20')
        edge = build_network([stairs], [], []).segments_of[stairs.iri][0]
        g = Graph()
        write_lengths(g, edge)
        real, equivalent = edge.lengths.rounded()
        self.assertEqual(set(g), {(edge.iri, piirrite.hasLength, Literal(real)),
                                  (edge.iri, piirrite.hasEquivalentLength, Literal(equivalent))})
        self.assertEqual(equivalent, Decimal('11.20'))


if __name__ == '__main__':
    unittest.main()
