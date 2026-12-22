#!/usr/bin/env python3
"""
build_pois.py -- zieht Tankstellen und Pausenorte aus dem OSM-Auszug einer
Region in eine SQLite-Datei, die die App offline durchsucht
(app/src/main/java/com/motoroute/data/poi/SqlitePoiIndex.kt).

Beschreibung und Schema: 1.Doku/Tanken_Pausen.md.

Gelesen werden Nodes und Ways. Ways (Tankstellen und Supermaerkte sind meist
als Flaeche gemappt) bekommen den Mittelpunkt ihrer Umringung. Relationen
bleiben aussen vor, sie kommen bei diesen Orten kaum vor.

Aufruf:
    build_pois.py <in.osm.pbf> <out.pois.sqlite> <region-id>
"""

import datetime
import math
import os
import sqlite3
import sys

# (Schluessel, Wert) -> Art. Muss zu PoiKind.code in der App passen.
KINDS = {
    ("amenity", "fuel"): "fuel",
    ("highway", "services"): "rest_area",
    ("highway", "rest_area"): "rest_area",
    ("amenity", "restaurant"): "restaurant",
    ("amenity", "biergarten"): "restaurant",
    ("amenity", "cafe"): "cafe",
    ("amenity", "ice_cream"): "cafe",
    ("amenity", "fast_food"): "fast_food",
    ("shop", "supermarket"): "supermarket",
    ("amenity", "toilets"): "toilets",
    ("tourism", "viewpoint"): "viewpoint",
}

# Bis zu diesem Abstand gelten zwei Eintraege gleicher Art als derselbe Ort,
# wenn die Namen gleich sind oder einer fehlt (Flaeche und Punkt doppelt gemappt).
DUPLICATE_METERS = 60.0

SCHEMA = """
CREATE TABLE pois (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,
    name TEXT,
    brand TEXT,
    lat INTEGER NOT NULL,   -- WGS84 * 1e6
    lon INTEGER NOT NULL,   -- WGS84 * 1e6
    hours TEXT              -- OSM opening_hours, unveraendert
);
CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""


def kind_of(tags):
    for (key, value), kind in KINDS.items():
        if tags.get(key) == value:
            return kind
    return None


def usable(kind, tags):
    """Nichts, vor dem man mit dem Motorrad vergeblich steht."""
    if tags.get("access") in ("no", "private"):
        return False
    if kind == "fuel":
        if tags.get("hgv") == "only":
            return False
        # Ausdruecklich ohne Benzin, z.B. reine LKW- oder Gastankstellen.
        return not (tags.get("fuel:octane_95") == "no" and tags.get("fuel:e10") != "yes")
    if kind == "toilets":
        return tags.get("access") != "customers"
    return True


def clean(text):
    text = " ".join((text or "").split())
    return text or None


def row_of(tags, lat, lon):
    """(kind, name, brand, lat, lon, hours) oder None."""
    kind = kind_of(tags)
    if kind is None or not usable(kind, tags):
        return None
    brand = clean(tags.get("brand") or tags.get("operator")) if kind == "fuel" else clean(tags.get("brand"))
    return (kind, clean(tags.get("name")), brand, lat, lon, clean(tags.get("opening_hours")))


def _meters(a, b):
    dy = (a[3] - b[3]) * 111_320.0
    dx = (a[4] - b[4]) * 111_320.0 * math.cos(math.radians(a[3]))
    return math.hypot(dx, dy)


def deduplicate(rows):
    """Fasst doppelt gemappte Orte zusammen, der vollstaendigere Eintrag gewinnt."""
    rows = sorted(rows, key=lambda r: -sum(v is not None for v in (r[1], r[2], r[5])))
    cell = 0.001  # rund 111 m Nord-Sued, 65 m Ost-West: groesser als DUPLICATE_METERS
    grid, kept = {}, []
    for r in rows:
        cy, cx = int(r[3] / cell), int(r[4] / cell)
        near = (o for dy in (-1, 0, 1) for dx in (-1, 0, 1)
                for o in grid.get((r[0], cy + dy, cx + dx), ()))
        if any((r[1] is None or o[1] is None or r[1] == o[1])
               and _meters(r, o) <= DUPLICATE_METERS for o in near):
            continue
        grid.setdefault((r[0], cy, cx), []).append(r)
        kept.append(r)
    return kept


def read(path):
    import osmium

    source = osmium.FileProcessor(path, osmium.osm.NODE | osmium.osm.WAY) \
        .with_locations() \
        .with_filter(osmium.filter.TagFilter(*KINDS))
    for obj in source:
        tags = obj.tags
        if obj.is_node():
            lat, lon = obj.location.lat, obj.location.lon
        else:
            points = [(n.lat, n.lon) for n in obj.nodes if n.location.valid()]
            if not points:
                continue
            lats, lons = zip(*points)
            lat, lon = (min(lats) + max(lats)) / 2, (min(lons) + max(lons)) / 2
        row = row_of(tags, lat, lon)
        if row:
            yield row


def write(rows, out, region):
    if os.path.exists(out):
        os.remove(out)
    db = sqlite3.connect(out)
    db.executescript(SCHEMA)
    rows = sorted(rows, key=lambda r: (r[0], r[3], r[4]))
    db.executemany(
        "INSERT INTO pois(kind, name, brand, lat, lon, hours) VALUES (?,?,?,?,?,?)",
        [(k, n, b, round(la * 1e6), round(lo * 1e6), h) for k, n, b, la, lo, h in rows])
    db.execute("CREATE INDEX idx_pois_kind_lat ON pois(kind, lat)")
    built = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    db.executemany("INSERT INTO meta VALUES (?,?)",
                   [("schema", "1"), ("region", region), ("built", built)])
    db.commit()
    db.execute("VACUUM")
    db.close()


def main(argv):
    if len(argv) != 4:
        print(__doc__)
        return 1
    _, src, out, region = argv
    rows = deduplicate(read(src))
    if not any(r[0] == "fuel" for r in rows):
        raise SystemExit("FEHLER: keine einzige Tankstelle in %s" % src)
    write(rows, out, region)
    counts = {}
    for r in rows:
        counts[r[0]] = counts.get(r[0], 0) + 1
    print("%s: %d Orte, %.1f MB  %s" % (region, len(rows), os.path.getsize(out) / 1e6, counts))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
