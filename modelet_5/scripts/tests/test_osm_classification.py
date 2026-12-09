"""Tests de non-régression du classement des lignes OSM (décision du 2026-12-08, voies praticables à pied).

Lancer depuis la racine du dépôt : python -m unittest modelet_5.scripts.tests.test_osm_classification
"""
import unittest

from modelet_5.scripts.sources.base import piirrite
from modelet_5.scripts.sources.osm import classify, is_navigable_line


class NavigableLineTest(unittest.TestCase):

    def test_small_roads_are_walkable(self):
        for highway in ('service', 'residential', 'unclassified', 'living_street', 'track', 'tertiary'):
            with self.subTest(highway=highway):
                self.assertTrue(is_navigable_line({'highway': highway}))

    def test_foot_no_always_wins(self):
        self.assertFalse(is_navigable_line({'highway': 'residential', 'foot': 'no'}))
        self.assertFalse(is_navigable_line({'highway': 'footway', 'foot': 'no'}))
        self.assertFalse(is_navigable_line({'highway': 'cycleway', 'foot': 'no'}))

    def test_major_roads_need_a_sidewalk_on_the_way(self):
        self.assertFalse(is_navigable_line({'highway': 'primary'}))
        self.assertFalse(is_navigable_line({'highway': 'secondary', 'sidewalk': 'no'}))
        self.assertFalse(is_navigable_line({'highway': 'secondary', 'sidewalk': 'separate'}))
        self.assertFalse(is_navigable_line({'highway': 'primary', 'bicycle': 'yes'}))
        self.assertTrue(is_navigable_line({'highway': 'primary', 'sidewalk': 'both'}))
        self.assertTrue(is_navigable_line({'highway': 'secondary', 'sidewalk:left': 'yes'}))
        self.assertTrue(is_navigable_line({'highway': 'primary', 'foot': 'designated'}))
        self.assertFalse(is_navigable_line({'highway': 'motorway'}))

    def test_platforms_are_walkable(self):
        for tags in ({'public_transport': 'platform'}, {'railway': 'platform'}, {'highway': 'platform'}):
            with self.subTest(tags=tags):
                self.assertTrue(is_navigable_line(tags))

    def test_previous_path_tags_unchanged(self):
        self.assertTrue(is_navigable_line({'highway': 'footway'}))
        self.assertTrue(is_navigable_line({'highway': 'corridor', 'level': '1'}))
        self.assertTrue(is_navigable_line({'highway': 'steps'}))
        self.assertFalse(is_navigable_line({'barrier': 'fence'}))
        self.assertFalse(is_navigable_line({'railway': 'tram'}))

    def test_classify_uses_the_rule(self):
        self.assertEqual(classify('way', 'LINESTRING', {'highway': 'service'}), piirrite.NavigablePath)
        self.assertEqual(classify('way', 'LINESTRING', {'highway': 'primary'}), piirrite.PolylineOfInterest)


if __name__ == '__main__':
    unittest.main()
