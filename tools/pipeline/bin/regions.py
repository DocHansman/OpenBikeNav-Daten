#!/usr/bin/env python3
"""
regions.py -- liest tools/pipeline/config/regions.json und beantwortet alles,
was Workflows und Skripte ueber Regionen wissen muessen.

Kein Workflow und kein anderes Skript kennt eine Region beim Namen. Wer eine
Region hinzufuegen will, aendert NUR die JSON-Datei.

Unterkommandos:
    matrix [--only <ids|all>]  GitHub-Actions-Matrix als JSON (eine Zeile)
    dem-matrix [--only ...]    Matrix der 5x5-Grad-Hoehenkacheln, jede einmal
    list                       alle IDs, eine je Zeile
    get <id> <feld>            einen aufgeloesten Feldwert ausgeben
    json <id>                  den vollstaendig aufgeloesten Regionseintrag
    dem-tiles <id>             die benoetigten .bef-Kacheln, je Zeile eine
    rd5-tiles <id>             die Routing-Kacheln der Region, je Zeile eine
    release <feld>             Feld aus dem "release"-Block
    check                      Konfiguration validieren (Exit 1 bei Fehler)

<ids> ist eine Region oder mehrere, mit Komma getrennt.

Beispiele:
    regions.py matrix --only all
    regions.py matrix --only de-nw,de-ni,nl-ge
    regions.py get de-by source
    regions.py dem-tiles de-by
"""

import json
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.environ.get(
    "OPENCURV_REGIONS_CONFIG",
    os.path.join(HERE, "..", "config", "regions.json"),
)

REQUIRED = ("id", "name", "source")


def load():
    with open(CONFIG) as fh:
        cfg = json.load(fh)
    defaults = cfg.get("defaults", {})
    out = []
    for r in cfg.get("regions", []):
        merged = dict(defaults)
        merged.update(r)
        out.append(merged)
    cfg["_resolved"] = out
    return cfg


def by_id(cfg, rid):
    for r in cfg["_resolved"]:
        if r["id"] == rid:
            return r
    raise SystemExit("FEHLER: unbekannte Region '%s'. Bekannt: %s"
                     % (rid, ", ".join(x["id"] for x in cfg["_resolved"])))


def select(cfg, only):
    """'all' oder eine kommagetrennte ID-Liste -> Regionseintraege."""
    if only in ("", "all", "*"):
        rs = [r for r in cfg["_resolved"] if r.get("enabled", True)]
    else:
        ids = [x.strip() for x in only.split(",") if x.strip()]
        rs = [by_id(cfg, x) for x in dict.fromkeys(ids)]
    if not rs:
        raise SystemExit("FEHLER: die Matrix waere leer -- ist jede Region "
                         "auf enabled:false gesetzt?")
    return rs


def grid(bbox):
    """Suedwestecken aller 5x5-Grad-Felder, die die bbox beruehrt."""
    minlon, minlat, maxlon, maxlat = bbox
    return [(lon, lat)
            for lon in range(math.floor(minlon / 5) * 5, math.floor(maxlon / 5) * 5 + 1, 5)
            for lat in range(math.floor(minlat / 5) * 5, math.floor(maxlat / 5) * 5 + 1, 5)]


def tile_name(lon, lat):
    return "%s%d_%s%d" % ("W" if lon < 0 else "E", abs(lon),
                          "S" if lat < 0 else "N", abs(lat))


def tile_corner(name):
    ew, ns = name.split("_")
    return (int(ew[1:]) * (-1 if ew[0] == "W" else 1),
            int(ns[1:]) * (-1 if ns[0] == "S" else 1))


def cells(region):
    """Die Felder einer Region: 'tiles' aus regions.json, sonst aus der bbox."""
    if region.get("tiles"):
        return [tile_corner(t) for t in region["tiles"]]
    if region.get("bbox"):
        return grid(region["bbox"])
    raise SystemExit("FEHLER: %s hat keine bbox in regions.json; ohne bbox sind "
                     "die Hoehen- und Routing-Kacheln nicht bestimmbar." % region["id"])


def bef_tiles(region):
    return sorted("srtm_%02d_%02d" % ((lon + 180) // 5 + 1, (60 - lat) // 5)
                  for lon, lat in cells(region))


def rd5_tiles(region):
    """Dateinamen, unter denen BRouter die Kacheln sucht (E5_N50.rd5)."""
    return sorted(tile_name(lon, lat) + ".rd5" for lon, lat in cells(region))


def cmd_check(cfg):
    errs = []
    seen = set()
    for r in cfg["_resolved"]:
        for k in REQUIRED:
            if not r.get(k):
                errs.append("Region ohne Pflichtfeld '%s': %r" % (k, r))
        rid = r.get("id", "?")
        if rid in seen:
            errs.append("doppelte Region-ID: %s" % rid)
        seen.add(rid)
        bb = r.get("bbox")
        if bb is not None:
            if len(bb) != 4:
                errs.append("%s: bbox braucht 4 Werte" % rid)
            elif not (bb[0] < bb[2] and bb[1] < bb[3]):
                errs.append("%s: bbox ist verdreht (min >= max)" % rid)
        lv = int(r.get("curveLevels", 16))
        if lv < 2 or lv > 256:
            errs.append("%s: curveLevels muss zwischen 2 und 256 liegen" % rid)
        ck = r.get("check")
        if ck is not None and len(ck) != 4:
            errs.append("%s: check braucht 4 Werte" % rid)
    for c in cfg.get("crossChecks", []):
        if len(c.get("check", [])) != 4:
            errs.append("crossCheck %r: check braucht 4 Werte" % c.get("name"))
        for x in c.get("regions", []):
            if x not in seen:
                errs.append("crossCheck %r: unbekannte Region %s" % (c.get("name"), x))
    rel = cfg.get("release", {})
    if int(rel.get("maxAssetBytes", 0)) > 2 * 1024 ** 3:
        errs.append("release.maxAssetBytes ueber dem GitHub-Limit von 2 GiB")
    if errs:
        for e in errs:
            print("KONFIGURATIONSFEHLER: " + e, file=sys.stderr)
        return 1
    print("regions.json ok: %d Regionen, %d davon aktiv"
          % (len(cfg["_resolved"]),
             sum(1 for r in cfg["_resolved"] if r.get("enabled", True))))
    return 0


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 1
    cfg = load()
    cmd = argv[1]

    if cmd == "check":
        return cmd_check(cfg)

    if cmd == "list":
        for r in cfg["_resolved"]:
            print(r["id"])
        return 0

    if cmd == "matrix":
        only = "all"
        if "--only" in argv:
            only = argv[argv.index("--only") + 1]
        rs = select(cfg, only)
        entries = [{
            "id": r["id"],
            "name": r["name"],
            "source": r["source"],
            "runner": r.get("runner", "ubuntu-latest"),
            "curveLevels": r.get("curveLevels", 16),
            "demArcsec": r.get("demArcsec", 1),
            "artifacts": r.get("artifacts", []),
        } for r in rs]
        print(json.dumps({"include": entries}, separators=(",", ":")))
        return 0

    if cmd == "dem-matrix":
        only = argv[argv.index("--only") + 1] if "--only" in argv else "all"
        need = {}
        for r in select(cfg, only):
            for t in bef_tiles(r):
                need[t] = min(need.get(t, 99), int(r.get("demArcsec", 1)))
        print(json.dumps({"include": [{"tile": t, "arcsec": a}
                                      for t, a in sorted(need.items())]},
                         separators=(",", ":")))
        return 0

    if cmd == "release":
        print(cfg.get("release", {}).get(argv[2], ""))
        return 0

    if cmd in ("get", "json", "dem-tiles", "rd5-tiles"):
        r = by_id(cfg, argv[2])
        if cmd == "json":
            print(json.dumps(r, indent=2, ensure_ascii=False))
        elif cmd in ("dem-tiles", "rd5-tiles"):
            for t in (bef_tiles if cmd == "dem-tiles" else rd5_tiles)(r):
                print(t)
        else:
            v = r.get(argv[3], "")
            if isinstance(v, (list, dict)):
                v = json.dumps(v, separators=(",", ":"))
            print(v)
        return 0

    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
