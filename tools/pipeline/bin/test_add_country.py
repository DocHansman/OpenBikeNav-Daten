#!/usr/bin/env python3
"""Tests fuer add_country.py, ohne Netz: python3 test_add_country.py"""

import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import add_country as ac  # noqa: E402
import regions  # noqa: E402


def props(gid, parent, **extra):
    url = ac.GEOFABRIK + "europe/" + gid + "-latest.osm.pbf"
    return dict(id=gid, parent=parent, name=gid.title(), urls={"pbf": url}, **extra)


INDEX = {p["id"]: p for p in [
    props("france", "europe", **{"iso3166-1:alpha2": ["FR"]}),
    props("alsace", "france"), props("corse", "france"), props("reunion", "france"),
    props("luxembourg", "europe", **{"iso3166-1:alpha2": ["LU"]}),
    props("norway", "europe", **{"iso3166-1:alpha2": ["NO"]}),
]}
SIZES = {"france": 4600, "alsace": 120, "corse": 40, "luxembourg": 45, "norway": 1300}


def size(url):
    return SIZES[url.split("/")[-1].split("-latest")[0]]


class AddCountry(unittest.TestCase):
    def test_small_country_stays_whole(self):
        r, = ac.skeleton(INDEX, "Luxemburg", size)
        self.assertEqual(("lu", "Luxemburg", "europe/luxembourg"), (r["id"], r["name"], r["source"]))

    def test_large_country_is_split(self):
        self.assertEqual(["fr-alsace", "fr-corse"],
                         [r["id"] for r in ac.skeleton(INDEX, "Frankreich", size)])

    def test_too_large_without_parts_is_refused(self):
        with self.assertRaises(SystemExit):
            ac.skeleton(INDEX, "Norwegen", size)

    def test_survey_ignores_islands_and_stray_tiles(self):
        # Festland bei 6 Grad Ost, eine Insel bei 7,5 und ein Zipfel bei -30.
        coords = {i: (6 + i * 0.001, 49.5) for i in range(900)}
        coords.update({10000 + i: (7.5 + i * 0.001, 49.5) for i in range(300)})
        coords.update({20000 + i: (-30 + i * 0.001, 38.0) for i in range(10)})
        ways = [range(900), range(10000, 10300), range(20000, 20010)]
        got = ac.survey(coords, ways, [(6.1, 49.5), (6.7, 49.5), (7.6, 49.5)])
        self.assertEqual(["E5_N45"], got["tiles"])
        self.assertEqual([6.0, 49.5, 7.799, 49.5], got["bbox"])
        self.assertEqual([6.1, 49.5, 6.7, 49.5], got["check"])

    def test_edit_keeps_rest_of_config(self):
        with open(regions.CONFIG, encoding="utf-8") as fh:
            text = fh.read()
        r = {"id": "xx", "name": "X", "source": "x", "land": "x"}
        added = ac.edit_regions(text, ac.append_new([r]))
        self.assertEqual(r, json.loads(added)["regions"][-1])
        self.assertEqual(added, ac.edit_regions(added, ac.append_new([r])))
        back = ac.edit_regions(added, lambda ls: [l for l in ls if json.loads(l).get("land") != "x"])
        self.assertEqual(text, back)

    def test_form_lists_the_same_countries(self):
        path = os.path.join(HERE, "..", "..", "..", ".github", "workflows", "land.yml")
        with open(path, encoding="utf-8") as fh:
            block = fh.read().split("# Laenderliste", 2)[1]
        self.assertEqual(list(ac.COUNTRIES), re.findall(r"^\s+- (.+)$", block, re.M))


class Tiles(unittest.TestCase):
    def test_names_round_trip(self):
        for corner in [(5, 50), (-5, 40), (0, 0), (-10, -5)]:
            self.assertEqual(corner, regions.tile_corner(regions.tile_name(*corner)))

    def test_explicit_tiles_win_over_bbox(self):
        r = {"id": "pt", "bbox": [-31.3, 32.6, -6.2, 42.2], "tiles": ["W10_N40"]}
        self.assertEqual(["W10_N40.rd5"], regions.rd5_tiles(r))
        self.assertEqual(["srtm_35_04"], regions.bef_tiles(r))


if __name__ == "__main__":
    unittest.main()
