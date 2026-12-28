#!/usr/bin/env python3
"""
add_to_catalog.py -- traegt nachgelieferte Dateien in einen fertigen Katalog ein.

Fuer Daten, die ohne den stundenlangen vollen Lauf dazukommen (siehe
.github/workflows/orte.yml in OpenBikeNav-Daten). Der Dateiname beginnt mit
der Region-ID: <region-id>.pois.sqlite, <region-id>.cameras.tsv.

Aufruf:
    add_to_catalog.py <catalog.json> <datei> [<datei> ...]
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import make_catalog  # noqa: E402


def add(catalog, paths):
    base_url = catalog["release"]["baseUrl"]
    regions = {r["id"]: r for r in catalog["regions"]}
    for path in paths:
        rid = os.path.basename(path).split(".", 1)[0]
        if rid not in regions:
            raise SystemExit("FEHLER: Region %s steht nicht im Katalog." % rid)
        region = regions[rid]
        entry = make_catalog.describe(path, base_url, make_catalog.DEFAULT_MAX, False)
        region["files"] = [f for f in region["files"] if f["name"] != entry["name"]] + [entry]
        region["totalBytes"] = sum(f.get("bytes", 0) for f in region["files"])
    unique = {f["name"]: f.get("bytes", 0) for r in catalog["regions"] for f in r["files"]}
    catalog["totalBytes"] = sum(unique.values()) + sum(
        f.get("bytes", 0) for f in catalog.get("shared", []))


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 1
    with open(argv[1]) as fh:
        catalog = json.load(fh)
    add(catalog, argv[2:])
    with open(argv[1], "w") as fh:
        json.dump(catalog, fh, indent=2, ensure_ascii=False)
        fh.write("\n")
    print("%s: %d Dateien eingetragen" % (argv[1], len(argv) - 2))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
