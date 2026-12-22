#!/usr/bin/env bash
# ===========================================================================
# extract_roads.sh -- schneidet aus einer BEWERTETEN Region alles heraus, was
# der Router nicht braucht: uebrig bleiben Strassen, Faehren und
# Abbiegeverbote samt allen Knoten, auf die sie verweisen.
#
# Der Auszug ist das, was die Regionsjobs an den gemeinsamen Routing-Job
# weiterreichen. Gebaeude, Landnutzung und Hausnummern waeren dort nur Ballast.
#
# Aufruf: extract_roads.sh <scored.osm.pbf> <out.osm.pbf>
# Braucht: osmium-tool
# ===========================================================================
set -euo pipefail

IN="${1:?Eingabedatei fehlt}"
OUT="${2:?Ausgabedatei fehlt}"
[ -f "$IN" ] || { echo "FEHLER: Eingabedatei nicht gefunden: $IN" >&2; exit 1; }
mkdir -p "$(dirname "$OUT")"

osmium tags-filter --no-progress --overwrite -o "$OUT" "$IN" \
  w/highway w/route=ferry 'r/type=restriction*'

[ -s "$OUT" ] || { echo "FEHLER: kein Strassenauszug entstanden: $OUT" >&2; exit 1; }
echo "Strassenauszug: $(( $(wc -c < "$IN") / 1048576 )) MB -> $(( $(wc -c < "$OUT") / 1048576 )) MB"
