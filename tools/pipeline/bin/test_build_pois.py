#!/usr/bin/env python3
"""Tests fuer build_pois.py und add_to_catalog.py: python3 tools/pipeline/bin/test_build_pois.py"""

import json
import os
import sqlite3
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import add_to_catalog  # noqa: E402
import build_pois  # noqa: E402

OSM = """<?xml version='1.0' encoding='UTF-8'?>
<osm version="0.6">
 <node id="1" lat="50.0" lon="7.0" version="1"><tag k="amenity" v="fuel"/><tag k="brand" v="Aral"/><tag k="opening_hours" v="24/7"/></node>
 <node id="2" lat="51.0" lon="7.0" version="1"/>
 <node id="3" lat="51.0002" lon="7.0" version="1"/>
 <node id="4" lat="51.0002" lon="7.0004" version="1"/>
 <node id="5" lat="51.0" lon="7.0004" version="1"/>
 <node id="6" lat="51.0001" lon="7.0002" version="1"><tag k="amenity" v="fuel"/></node>
 <node id="7" lat="52.0" lon="7.0" version="1"><tag k="amenity" v="fuel"/><tag k="hgv" v="only"/></node>
 <node id="8" lat="52.0" lon="8.0" version="1"><tag k="amenity" v="toilets"/><tag k="access" v="customers"/></node>
 <node id="9" lat="52.0" lon="9.0" version="1"><tag k="amenity" v="cafe"/><tag k="name" v="Eins"/></node>
 <node id="10" lat="52.0001" lon="9.0" version="1"><tag k="amenity" v="cafe"/><tag k="name" v="Zwei"/></node>
 <node id="11" lat="52.0" lon="10.0" version="1"><tag k="amenity" v="bench"/></node>
 <way id="20" version="1"><nd ref="2"/><nd ref="3"/><nd ref="4"/><nd ref="5"/><nd ref="2"/>
  <tag k="amenity" v="fuel"/><tag k="operator" v="Freie  Tankstelle"/></way>
</osm>
"""


class BuildPois(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.src = os.path.join(self.dir.name, "in.osm")
        with open(self.src, "w") as fh:
            fh.write(OSM)

    def test_datei(self):
        out = os.path.join(self.dir.name, "x.pois.sqlite")
        self.assertEqual(build_pois.main(["", self.src, out, "x"]), 0)
        db = sqlite3.connect(out)
        fuel = db.execute("SELECT brand, lat, lon, hours FROM pois WHERE kind='fuel' ORDER BY lat").fetchall()
        # Flaeche und Punkt derselben Tankstelle sind einmal da, die LKW-Tankstelle fehlt.
        self.assertEqual(fuel, [("Aral", 50000000, 7000000, "24/7"),
                                ("Freie Tankstelle", 51000100, 7000200, None)])
        # Zwei Cafes nebeneinander bleiben zwei, Kundentoilette und Bank fehlen.
        self.assertEqual(db.execute("SELECT kind, count(*) FROM pois GROUP BY kind").fetchall(),
                         [("cafe", 2), ("fuel", 2)])

    def test_katalog(self):
        name = os.path.join(self.dir.name, "de-xx.pois.sqlite")
        with open(name, "wb") as fh:
            fh.write(b"neu")
        catalog = {"release": {"baseUrl": "https://example.org/r"}, "totalBytes": 10, "regions": [
            {"id": "de-xx", "totalBytes": 10, "files": [{"name": "de-xx.pmtiles", "bytes": 10}]}]}
        for _ in range(2):  # ein zweiter Lauf ersetzt, statt doppelt einzutragen
            add_to_catalog.add(catalog, [name])
        region = catalog["regions"][0]
        self.assertEqual([f["name"] for f in region["files"]], ["de-xx.pmtiles", "de-xx.pois.sqlite"])
        self.assertEqual(region["files"][1]["kind"], "pois")
        self.assertEqual(region["files"][1]["url"], "https://example.org/r/de-xx.pois.sqlite")
        self.assertEqual((region["totalBytes"], catalog["totalBytes"]), (13, 13))
        json.dumps(catalog)

    def test_unbekannte_region(self):
        name = os.path.join(self.dir.name, "de-yy.pois.sqlite")
        open(name, "w").close()
        with self.assertRaises(SystemExit):
            add_to_catalog.add({"release": {"baseUrl": ""}, "regions": []}, [name])


if __name__ == "__main__":
    unittest.main()
