#!/usr/bin/env python3
"""Tests fuer build_cameras.py: python3 tools/pipeline/bin/test_build_cameras.py (braucht osmium-tool)."""

import contextlib
import io
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_cameras  # noqa: E402

# Eine Strasse von Sued nach Nord, Blitzer oestlich davon: rechts fuer Fahrer nach Norden.
OSM = """<?xml version='1.0' encoding='UTF-8'?>
<osm version="0.6">
 <node id="1" lat="50.000" lon="7.0" version="1"/>
 <node id="2" lat="50.010" lon="7.0" version="1"/>
 <node id="3" lat="50.004" lon="7.0" version="1"/>
 <node id="4" lat="50.006" lon="7.0" version="1"/>
 <node id="10" lat="50.001" lon="7.0001" version="1"><tag k="highway" v="speed_camera"/><tag k="direction" v="180"/></node>
 <node id="11" lat="50.002" lon="7.0001" version="1"><tag k="highway" v="speed_camera"/><tag k="direction" v="0"/></node>
 <node id="12" lat="50.003" lon="7.0001" version="1"><tag k="highway" v="speed_camera"/><tag k="maxspeed" v="70"/></node>
 <node id="13" lat="50.005" lon="7.0001" version="1"><tag k="highway" v="speed_camera"/></node>
 <node id="14" lat="50.0051" lon="7.0001" version="1"/>
 <node id="15" lat="50.0052" lon="7.0001" version="1"/>
 <node id="16" lat="50.007" lon="7.0001" version="1"><tag k="highway" v="speed_camera"/><tag k="direction" v="0;180"/></node>
 <node id="21" lat="50.000" lon="7.1" version="1"/>
 <node id="22" lat="50.010" lon="7.1" version="1"/>
 <node id="23" lat="50.000" lon="7.1003" version="1"/>
 <node id="24" lat="50.010" lon="7.1003" version="1"/>
 <node id="30" lat="50.002" lon="7.1004" version="1"><tag k="highway" v="speed_camera"/></node>
 <node id="31" lat="50.004" lon="7.10015" version="1"><tag k="highway" v="speed_camera"/></node>
 <way id="1" version="1"><nd ref="1"/><nd ref="2"/><tag k="highway" v="secondary"/></way>
 <way id="2" version="1"><nd ref="22"/><nd ref="21"/><tag k="highway" v="primary"/><tag k="oneway" v="yes"/></way>
 <way id="3" version="1"><nd ref="23"/><nd ref="24"/><tag k="highway" v="primary"/><tag k="oneway" v="yes"/></way>
 <relation id="1" version="1"><member type="node" ref="4" role="from"/><member type="node" ref="3" role="to"/>
  <member type="node" ref="13" role="device"/><tag k="enforcement" v="maxspeed"/><tag k="maxspeed" v="50"/></relation>
 <relation id="2" version="1"><member type="node" ref="4" role="from"/><member type="node" ref="3" role="to"/>
  <member type="node" ref="14" role="device"/><tag k="enforcement" v="maxspeed"/></relation>
 <relation id="3" version="1"><member type="node" ref="3" role="from"/><member type="node" ref="4" role="to"/>
  <member type="node" ref="14" role="device"/><tag k="enforcement" v="maxspeed"/></relation>
 <relation id="4" version="1"><member type="node" ref="15" role="device"/><tag k="enforcement" v="maxheight"/></relation>
</osm>
"""


class BuildCameras(unittest.TestCase):
    def build(self, region):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = os.path.join(tmp, "in.osm"), os.path.join(tmp, "out.cameras.tsv")
            with open(src, "w") as fh:
                fh.write(OSM)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(0, build_cameras.main(["", src, dst, region]))
            with open(dst) as fh:
                lines = fh.read().splitlines()
        self.assertIn("direction=travel", lines[0])
        return {tuple(line.split("\t")[:2]): line.split("\t")[2:] for line in lines[1:]}

    def direction(self, rows, lat, lon="7.0001000"):
        return rows["%.7f" % lat, lon][0]

    def test_tag_is_the_way_the_camera_faces(self):
        rows = self.build("de-nw")
        self.assertEqual("0", self.direction(rows, 50.001))
        self.assertEqual("", self.direction(rows, 50.002), "das Tag widerspricht der Strassenseite")

    def test_tag_is_the_direction_of_travel_in_the_netherlands(self):
        rows = self.build("nl-ge")
        self.assertEqual("", self.direction(rows, 50.001))
        self.assertEqual("0", self.direction(rows, 50.002))

    def test_left_hand_traffic(self):
        rows = self.build("gb-england")
        self.assertEqual("", self.direction(rows, 50.001))
        self.assertEqual("180", self.direction(rows, 50.002))

    def test_side_of_the_road_alone_is_not_enough(self):
        self.assertEqual(["", "70", ""], self.build("de-nw")["50.0030000", "7.0001000"])

    def test_relation_wins_over_the_side_of_the_road(self):
        self.assertEqual(["180", "50", ""], self.build("de-nw")["50.0050000", "7.0001000"])

    def test_two_relations_or_two_bearings_mean_both_directions(self):
        rows = self.build("de-nw")
        self.assertEqual("", self.direction(rows, 50.0051))
        self.assertEqual("", self.direction(rows, 50.007))

    def test_other_enforcement_is_no_camera(self):
        self.assertNotIn(("50.0052000", "7.0001000"), self.build("de-nw"))

    def test_oneway_carriageway_unless_the_camera_stands_between_two(self):
        rows = self.build("de-nw")
        self.assertEqual("0", self.direction(rows, 50.002, "7.1004000"))
        self.assertEqual("", self.direction(rows, 50.004, "7.1001500"))


if __name__ == "__main__":
    unittest.main()
