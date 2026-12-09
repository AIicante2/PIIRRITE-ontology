"""Tests de non-régression du classement des lignes OSM (décision du 2026-12-08, voies praticables à pied).

Lancer depuis la racine du dépôt : python -m unittest modelet_5.scripts.tests.test_osm_classification
"""
import unittest

from modelet_5.scripts.sources.base import piirrite
from shapely.geometry import box

from rdflib import URIRef

from modelet_5.scripts.sources.osm import classify, is_navigable_line, touches_outline
from modelet_5.scripts.sources.osm_tags import OSM_WIKI_KEY, value_name


class NavigableLineTest(unittest.TestCase):

    def test_small_roads_are_walkable(self):
        for highway in ('service', 'residential', 'unclassified', 'living_street', 'track', 'tertiary'):
            with self.subTest(highway=highway):
                self.assertTrue(is_navigable_line({'highway': highway}))

    def test_foot_no_always_wins(self):
        self.assertFalse(is_navigable_line({'highway': 'residential', 'foot': 'no'}))
        self.assertFalse(is_navigable_line({'highway': 'footway', 'foot': 'no'}))
        self.assertFalse(is_navigable_line({'highway': 'cycleway', 'foot': 'no'}))

    def test_use_sidepath_sends_pedestrians_to_the_sidewalk(self):
        self.assertFalse(is_navigable_line({'highway': 'tertiary', 'foot': 'use_sidepath'}))
        self.assertFalse(is_navigable_line({'highway': 'cycleway', 'foot': 'use_sidepath'}))
        self.assertTrue(is_navigable_line({'highway': 'tertiary', 'foot': 'private'}))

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


class OutlineTest(unittest.TestCase):
    """Decision of 2026-12-09: only the elements that touch the campus outline enter the ABox."""
    outline = box(4.86, 45.77, 4.88, 45.79)

    def test_ways_and_relations_outside_the_outline_are_dropped(self):
        self.assertFalse(touches_outline('way', 'POLYGON((4.80 45.70,4.81 45.70,4.81 45.71,4.80 45.70))', self.outline))
        self.assertFalse(touches_outline('relation', 'MULTIPOLYGON(((4.80 45.70,4.81 45.70,4.81 45.71,4.80 45.70)))',
                                         self.outline))

    def test_ways_crossing_the_outline_are_kept(self):
        self.assertTrue(touches_outline('way', 'LINESTRING(4.85 45.78,4.87 45.78)', self.outline))
        self.assertTrue(touches_outline('way', 'LINESTRING(4.87 45.78,4.871 45.781)', self.outline))

    def test_nodes_are_always_kept(self):
        self.assertTrue(touches_outline('node', 'POINT(4.80 45.70)', self.outline))

    def test_no_outline_keeps_everything(self):
        self.assertTrue(touches_outline('way', 'LINESTRING(4.80 45.70,4.81 45.70)', None))


class ValueNameTest(unittest.TestCase):
    """Decision of 2026-12-09: value IRIs of raw OSM keys keep the full key, so that two keys never collide."""

    def test_raw_keys_with_a_namespace_do_not_collide(self):
        names = {value_name(URIRef(OSM_WIKI_KEY + k)) for k in ('height', 'roof:height', 'building:height')}
        self.assertEqual(len(names), 3)
        self.assertEqual(value_name(URIRef(OSM_WIKI_KEY + 'roof:height')), 'roof%3Aheight')

    def test_vocabulary_properties_keep_their_local_name(self):
        self.assertEqual(value_name(URIRef('https://w3id.org/piirrite/vocabulary#Foot')), 'Foot')
        self.assertEqual(value_name(URIRef(OSM_WIKI_KEY + 'heated')), 'heated')


if __name__ == '__main__':
    unittest.main()
