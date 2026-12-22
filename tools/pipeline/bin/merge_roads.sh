#!/usr/bin/env bash
# ===========================================================================
# merge_roads.sh -- fuegt die Strassenauszuege aller Regionen zu EINER Datei
# zusammen, aus der dann jede Routing-Kachel genau einmal gebaut wird.
#
# Warum: BRouter liest je 5x5-Grad-Feld genau eine Datei. NRW, Niedersachsen
# und der Osten der Niederlande liegen alle in E5_N50 -- je Region gebaut,
# passt nur eine davon aufs Handy, und an der Grenze endet das Netz.
#
# Strassen, die eine Grenze kreuzen, stehen vollstaendig in beiden Auszuegen.
# 'osmium merge' entfernt gleiche Objekte gleicher Version. Haben zwei Auszuege
# verschiedene Tagesstaende, bleiben zwei Versionen uebrig; 'time-filter'
# behaelt davon die neueste.
#
# Aufruf: merge_roads.sh <out.osm.pbf> <in.osm.pbf>...
# Braucht: osmium-tool
# ===========================================================================
set -euo pipefail

OUT="${1:?Ausgabedatei fehlt}"
shift
[ $# -gt 0 ] || { echo "FEHLER: keine Eingabedateien angegeben." >&2; exit 1; }
for f in "$@"; do
  [ -s "$f" ] || { echo "FEHLER: Eingabedatei fehlt oder ist leer: $f" >&2; exit 1; }
done
mkdir -p "$(dirname "$OUT")"

ALL="${OUT%.osm.pbf}.versions.osh.pbf"
osmium merge --no-progress --overwrite -o "$ALL" "$@"
osmium time-filter --no-progress --overwrite -o "$OUT" "$ALL"
rm -f "$ALL"

# Nur Bericht, kein Abbruch: einzelne fehlende Knoten kommen schon in den
# Rohdaten vor, BRouter laesst die betroffenen Wege dann aus.
osmium check-refs --no-progress "$OUT" 2>&1 || true
echo "Zusammengefuehrt: $# Auszuege -> $(( $(wc -c < "$OUT") / 1048576 )) MB"
