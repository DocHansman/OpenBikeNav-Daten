#!/usr/bin/env bash
# ===========================================================================
# verify_routing.sh -- Abnahme der gemeinsam gebauten Routing-Kacheln.
#
#   1. verify_region.sh fuer jede Region, die in den Kacheln stecken soll
#   2. jede Probefahrt aus 'crossChecks' in regions.json, deren Regionen alle
#      dabei sind -- der eigentliche Beweis, dass die Grenze durchlaessig ist
#
# Aufruf: verify_routing.sh <rd5-dir> <region-id>... [--expect-elevation]
# ===========================================================================
set -euo pipefail

RD5DIR="$(cd "${1:?rd5-Verzeichnis fehlt}" && pwd)"
shift
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PY="${OPENCURV_PYTHON:-python3}"
JAR="${OPENCURV_BROUTER_JAR:?OPENCURV_BROUTER_JAR muss gesetzt sein}"

IDS=(); OPTS=()
for a in "$@"; do
  case "$a" in --*) OPTS+=("$a") ;; *) IDS+=("$a") ;; esac
done
[ "${#IDS[@]}" -gt 0 ] || { echo "FEHLER: keine Region angegeben." >&2; exit 1; }

# Alles pruefen und erst am Ende abbrechen: sonst zeigt jeder lange Lauf nur
# den jeweils ersten Fehler.
BAD=()
for r in "${IDS[@]}"; do
  echo "== $r"
  "$HERE/verify_region.sh" "$RD5DIR" "$r" ${OPTS[@]+"${OPTS[@]}"} 2>&1 || BAD+=("$r")
done

# Profile und Klassen der letzten Regionsabnahme weiterbenutzen.
WORK="${OPENCURV_VERIFY_WORK:-${TMPDIR:-/tmp}/opencurv-verify-${IDS[-1]}}"
CHECKS="$("$PY" - "$HERE" "${IDS[@]}" <<'PYEOF'
import sys
sys.path.insert(0, sys.argv[1])
import regions as R
have = set(sys.argv[2:])
for c in R.load().get("crossChecks", []):
    if set(c["regions"]) <= have:
        print("%s|%s" % (c["name"], " ".join(map(str, c["check"]))))
PYEOF
)"
while IFS='|' read -r name wp; do
  [ -n "$name" ] || continue
  # shellcheck disable=SC2086
  OUT=$(java -cp "$JAR:$WORK/classes" RouteCheck "$RD5DIR" "$WORK/profiles" vfy_neutral $wp </dev/null) \
    || { echo "ABNAHME FEHLGESCHLAGEN (Grenze $name): $OUT"; BAD+=("$name"); continue; }
  # BRouter haengt ein Ziel ausserhalb des Netzes stillschweigend an die
  # naechste bekannte Strasse. "Route gefunden" beweist also nichts; erst eine
  # Route, die mindestens so lang ist wie die Luftlinie, kommt wirklich an.
  # shellcheck disable=SC2086
  "$PY" - "$OUT" $wp <<'PYEOF' || { echo "ABNAHME FEHLGESCHLAGEN (Grenze $name): $OUT"; BAD+=("$name"); continue; }
import math, re, sys
dist = int(re.search(r"DIST=(\d+)m", sys.argv[1]).group(1))
lon1, lat1, lon2, lat2 = (math.radians(float(x)) for x in sys.argv[2:6])
h = (math.sin((lat2 - lat1) / 2) ** 2
     + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2)
air = 2 * 6371000 * math.asin(math.sqrt(h))
if dist < 0.98 * air:
    raise SystemExit("Die Route endet an der Grenze: %.1f km bei %.1f km Luftlinie."
                     % (dist / 1000, air / 1000))
PYEOF
  echo "ok: ueber die Grenze, $name: $OUT"
done <<< "$CHECKS"
if [ "${#BAD[@]}" -gt 0 ]; then
  printf 'ROUTING-ABNAHME GESCHEITERT an: %s\n' "$(IFS=,; echo "${BAD[*]}")" >&2
  exit 1
fi
echo "ROUTING-ABNAHME BESTANDEN: ${#IDS[@]} Regionen"
