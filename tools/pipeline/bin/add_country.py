#!/usr/bin/env python3
"""
add_country.py -- nimmt ein Land in regions.json auf oder entfernt es wieder.

Wird von .github/workflows/land.yml aufgerufen. Alles Noetige kommt aus dem
Verzeichnis von Geofabrik (index-v1.json) und aus den OSM-Daten selbst:

  * Ist der Auszug des Landes zu gross fuer einen Runner, wird es in die
    Teilgebiete zerlegt, die Geofabrik anbietet.
  * bbox und Kacheln folgen den wirklich vorhandenen Strassen. Die Umrisse von
    Geofabrik reichen weit aufs Meer, und Portugal enthaelt die Azoren.
  * Start und Ziel der Probefahrt ('check') sind zwei Orte, die am selben
    zusammenhaengenden Strassennetz liegen, nicht auf zwei Inseln.

Aufruf:
    add_country.py laender                 Auswahlliste, je Zeile ein Land
    add_country.py id <Land>               Geofabrik-ID des Landes
    add_country.py plan <Land>             Regionen und Groessen anzeigen
    add_country.py add <Land>              in regions.json eintragen
    add_country.py remove <Land>           wieder austragen
    add_country.py merge <regions.json>    dort neue Regionen uebernehmen
"""

import collections
import json
import math
import os
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import regions as regions_mod  # noqa: E402

GEOFABRIK = "https://download.geofabrik.de/"

# Anzeigename -> ID im Verzeichnis von Geofabrik. Muss mit der Auswahlliste in
# land.yml uebereinstimmen (test_add_country.py prueft das).
COUNTRIES = {
    "Albanien": "albania",
    "Andorra": "andorra",
    "Belgien": "belgium",
    "Bosnien und Herzegowina": "bosnia-herzegovina",
    "Bulgarien": "bulgaria",
    "Dänemark": "denmark",
    "Estland": "estonia",
    "Finnland": "finland",
    "Frankreich": "france",
    "Griechenland": "greece",
    "Großbritannien": "united-kingdom",
    "Irland und Nordirland": "ireland-and-northern-ireland",
    "Italien": "italy",
    "Kroatien": "croatia",
    "Lettland": "latvia",
    "Liechtenstein": "liechtenstein",
    "Litauen": "lithuania",
    "Luxemburg": "luxembourg",
    "Montenegro": "montenegro",
    "Nordmazedonien": "macedonia",
    "Norwegen": "norway",
    "Österreich": "austria",
    "Polen": "poland",
    "Portugal": "portugal",
    "Rumänien": "romania",
    "Schweden": "sweden",
    "Schweiz": "switzerland",
    "Serbien": "serbia",
    "Slowakei": "slovakia",
    "Slowenien": "slovenia",
    "Spanien": "spain",
    "Tschechien": "czech-republic",
    "Ungarn": "hungary",
}

# Teilgebiete, die Geofabrik mitliefert, die aber niemand auf einer Tour durch
# das Land braucht: Uebersee, Exklaven, und Nordirland steckt schon in Irland.
SKIP = {"guadeloupe", "guyane", "martinique", "mayotte", "reunion",
        "ceuta", "melilla", "svalbard-janmayen", "bermuda", "falklands",
        "northern-ireland"}

# Der Kurven-Scorer haelt eine Region im Speicher. Die groessten bisher
# gebauten Auszuege (Bayern 862 MB, NRW 921 MB) brauchen rund 10 von 16 GB.
# Tschechien (957) und Schweden (1124) liegen darueber und sind nicht erprobt.
MAX_REGION_MB = 1150
# Alle Strassen laufen durch EINEN Routing-Job, alle Dateien durch EINEN
# Release-Job. Geschaetzte Obergrenze mit Reserve, nicht ausgemessen.
MAX_ADDED_MB = 10000
MAX_REGIONS = 150

MAJOR = {"primary", "secondary", "tertiary"}
# Eine Kachel mit weniger Strassenpunkten ist nur ein Zipfel oder eine
# Faehrlinie; die Abnahme wuerde sie als leer ablehnen.
MIN_NODES_PER_TILE = 500


def curl(*args):
    return subprocess.run(
        ["curl", "-sSL", "-f", "--retry", "8", "--retry-delay", "30",
         "--retry-all-errors", *args],
        check=True, stdout=subprocess.PIPE).stdout


def load_index():
    features = json.loads(curl(GEOFABRIK + "index-v1.json"))["features"]
    return {f["properties"]["id"]: f["properties"] for f in features}


def size_mb(url):
    head = curl("-I", url).decode("latin-1")
    return int(re.findall(r"(?im)^content-length:\s*(\d+)", head)[-1]) / 1e6


def units(index, gid, size=size_mb):
    """Zerlegt gid, bis jeder Teil auf einen Runner passt: [(props, MB)]."""
    props = index[gid]
    mb = size(props["urls"]["pbf"])
    if mb <= MAX_REGION_MB:
        return [(props, mb)]
    children = sorted((p for p in index.values() if p.get("parent") == gid
                       and p["id"].split("/")[-1] not in SKIP),
                      key=lambda p: p["id"])
    if not children:
        raise SystemExit(
            "FEHLER: %s ist mit %d MB zu gross (Grenze %d MB), und Geofabrik "
            "bietet keine Teilgebiete an." % (props["name"], mb, MAX_REGION_MB))
    return [u for c in children for u in units(index, c["id"], size)]


def skeleton(index, land, size=size_mb):
    gid = COUNTRIES[land]
    top = index[gid]
    iso = (top.get("iso3166-1:alpha2") or [gid])[0].lower()
    out = []
    for props, mb in units(index, gid, size):
        whole = props["id"] == gid
        url = props["urls"]["pbf"]
        out.append({
            "id": iso if whole else "%s-%s" % (iso, props["id"].split("/")[-1]),
            "name": land if whole else props["name"],
            "country": top["name"],
            "land": gid,
            "source": url[len(GEOFABRIK):-len("-latest.osm.pbf")],
            "pbfMB": round(mb),
        })
    return out


def distance_km(a, b):
    lon1, lat1, lon2, lat2 = map(math.radians, (*a, *b))
    h = (math.sin((lat2 - lat1) / 2) ** 2
         + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
    return 2 * 6371 * math.asin(math.sqrt(h))


def survey(coords, ways, towns):
    """bbox, Kacheln und Probefahrt aus dem Strassennetz.

    coords: Node-ID -> (lon, lat); ways: Listen von Node-IDs; towns: [(lon, lat)]
    """
    parent = {}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for refs in ways:
        refs = [n for n in refs if n in coords]
        for n in refs:
            parent.setdefault(n, n)
        for a, b in zip(refs, refs[1:]):
            parent[find(a)] = find(b)
    if not parent:
        raise SystemExit("FEHLER: keine Strassen im Auszug.")

    def tile(p):
        return (math.floor(p[0] / 5) * 5, math.floor(p[1] / 5) * 5)

    per_tile = collections.Counter(tile(coords[n]) for n in parent)
    most = max(per_tile.values())
    kept = {t for t, n in per_tile.items() if n >= min(MIN_NODES_PER_TILE, most)}
    pts = [coords[n] for n in parent if tile(coords[n]) in kept]
    bbox = [round(f(p[i] for p in pts), 4) for f, i in ((min, 0), (min, 1), (max, 0), (max, 1))]

    biggest = collections.Counter(find(n) for n in parent).most_common(1)[0][0]
    step = 0.02
    near = collections.defaultdict(list)
    for n in parent:
        if find(n) == biggest and tile(coords[n]) in kept:
            p = coords[n]
            near[(int(p[0] // step), int(p[1] // step))].append(p)
    starts = []
    for t in towns:
        cx, cy = int(t[0] // step), int(t[1] // step)
        found = [p for x in (-1, 0, 1) for y in (-1, 0, 1) for p in near.get((cx + x, cy + y), ())]
        if found:
            starts.append(min(found, key=lambda p: distance_km(p, t)))
    starts = starts[:400]
    mid = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
    best = None
    for i, a in enumerate(starts):
        for b in starts[i + 1:]:
            d = distance_km(a, b)
            if d < 8:
                continue
            off = distance_km(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), mid)
            rank = abs(d - 45) + 0.1 * off
            if best is None or rank < best[0]:
                best = (rank, a, b)
    if best is None:
        raise SystemExit("FEHLER: keine zwei Orte fuer eine Probefahrt gefunden.")
    return {
        "bbox": bbox,
        "tiles": [regions_mod.tile_name(lon, lat) for lon, lat in sorted(kept)],
        "check": [round(x, 5) for x in (*best[1], *best[2])],
    }


def survey_extract(source):
    """Laedt einen Auszug und wertet Hauptstrassen und Orte aus."""
    import osmium

    class Reader(osmium.SimpleHandler):
        def __init__(self):
            super().__init__()
            self.coords, self.ways, self.towns = {}, [], {"city": [], "town": [], "village": []}

        def node(self, n):
            self.coords[n.id] = (n.location.lon, n.location.lat)
            place = n.tags.get("place")
            if place in self.towns:
                self.towns[place].append((n.location.lon, n.location.lat))

        def way(self, w):
            if w.tags.get("highway") in MAJOR:
                self.ways.append([n.ref for n in w.nodes])

    with tempfile.TemporaryDirectory() as tmp:
        raw, slim = os.path.join(tmp, "raw.osm.pbf"), os.path.join(tmp, "slim.osm.pbf")
        curl("-o", raw, GEOFABRIK + source + "-latest.osm.pbf")
        subprocess.run(["osmium", "tags-filter", "--no-progress", "-o", slim, raw,
                        "w/highway=" + ",".join(sorted(MAJOR)),
                        "n/place=city,town,village"], check=True)
        os.remove(raw)
        r = Reader()
        r.apply_file(slim)
    towns = r.towns["city"] + r.towns["town"]
    if len(towns) < 10:
        towns += r.towns["village"]
    return survey(r.coords, r.ways, towns)


# regions.json ist von Hand formatiert, eine Region je Zeile. Nur dieser Block
# wird neu geschrieben, der Rest bleibt Zeichen fuer Zeichen erhalten.
BLOCK = re.compile(r'(\n  "regions": \[\n)(.*?)(\n  \])', re.S)


def edit_regions(text, change):
    m = BLOCK.search(text)
    # Leerzeilen zwischen den Laendern bleiben an der folgenden Region haengen.
    lines = [l.rstrip(",") for l in re.findall(r"\s*\{.*\},?", m.group(2))]
    lines[1:] = [l[1:] for l in lines[1:]]
    lines = change(lines)
    return text[:m.end(1)] + ",\n".join(lines) + text[m.start(3):]


def write_config(change):
    with open(regions_mod.CONFIG, encoding="utf-8") as fh:
        text = fh.read()
    new = edit_regions(text, change)
    json.loads(new)
    with open(regions_mod.CONFIG, "w", encoding="utf-8") as fh:
        fh.write(new)


def as_line(region):
    return "    " + json.dumps(region, ensure_ascii=False)


def append_new(new):
    """Haengt Regionen an, deren ID noch fehlt."""
    def change(lines):
        have = {json.loads(l)["id"] for l in lines}
        return lines + [as_line(r) for r in new if r["id"] not in have]
    return change


def check_room(cfg, new):
    old = [r for r in cfg["regions"] if r.get("land") != new[0]["land"]]
    total = sum(r.get("pbfMB", 0) for r in old + new)
    if total > MAX_ADDED_MB or len(old) + len(new) > MAX_REGIONS:
        raise SystemExit(
            "FEHLER: zu viel auf einmal: %d Regionen, %d MB zusaetzliche Rohdaten "
            "(Grenzen: %d und %d MB). Entferne zuerst ein anderes Land."
            % (len(old) + len(new), total, MAX_REGIONS, MAX_ADDED_MB))


def main(argv):
    cmd = argv[1] if len(argv) > 1 else ""
    if cmd == "laender":
        print("\n".join(COUNTRIES))
        return 0
    if len(argv) != 3:
        print(__doc__)
        return 1
    arg = argv[2]
    if cmd == "merge":
        with open(arg, encoding="utf-8") as fh:
            write_config(append_new([r for r in json.load(fh)["regions"] if r.get("land")]))
        return 0
    if arg not in COUNTRIES:
        raise SystemExit("FEHLER: unbekanntes Land '%s'." % arg)
    gid = COUNTRIES[arg]
    if cmd == "id":
        print(gid)
        return 0
    cfg = regions_mod.load()
    present = [r["id"] for r in cfg["regions"] if r.get("land") == gid]
    if cmd == "remove":
        if not present:
            raise SystemExit("FEHLER: %s ist nicht aufgenommen." % arg)
        write_config(lambda lines: [l for l in lines if json.loads(l).get("land") != gid])
        print("Entfernt: " + ", ".join(present))
        return 0
    if cmd in ("plan", "add"):
        if present:
            raise SystemExit("FEHLER: %s ist schon dabei." % arg)
        new = skeleton(load_index(), arg)
        check_room(cfg, new)
        print("| Region | Kennung | Rohdaten |\n|---|---|---|")
        for r in new:
            print("| %s | `%s` | %d MB |" % (r["name"], r["id"], r["pbfMB"]))
        sys.stdout.flush()
        if cmd == "add":
            for r in new:
                r.update(survey_extract(r["source"]))
            write_config(append_new(new))
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
