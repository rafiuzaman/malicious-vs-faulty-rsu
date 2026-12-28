#!/bin/bash
# make_traces.sh OUTDIR RUN VEHICLES SPEED_KMH [SIMTIME] -- one vehicle trace with SUMO 1.28 (ns-2 format).
# Street grid of 1500 x 1500 m (5 x 5 crossings, blocks of 375 m, one lane in each direction). All vehicles depart in the
# first 20 s on long random routes, so that their number stays constant. The SUMO seed is 1000*RUN + VEHICLES + SPEED.
# SUMO_HOME must be set. Output: OUTDIR/v<VEHICLES>_s<SPEED>_r<RUN>.tcl
set -u
OUT=$(realpath -m "$1"); RUN=$2; N=$3; KMH=$4; T=${5:-320}; : "${SUMO_HOME:?set SUMO_HOME}"; PY=${PYTHON:-python3}
F="$OUT/v${N}_s${KMH}_r${RUN}.tcl"; [ -s "$F" ] && { echo "exists $(basename "$F")"; exit 0; }
mkdir -p "$OUT"; W=$(mktemp -d); cd "$W" || exit 5
MS=$($PY -c "print(round($KMH/3.6, 2))"); NET="$OUT/grid_s$KMH.net.xml"
[ -s "$NET" ] || netgenerate --grid --grid.number=5 --grid.length=375 --default.lanenumber=1 --default.speed=$MS \
    --no-turnarounds false -o "$NET" > /dev/null
SEED=$((1000 * RUN + N + KMH)); P=$($PY -c "print(20.0/$N)")
"$PY" "$SUMO_HOME/tools/randomTrips.py" -n "$NET" -b 0 -e 20 -p "$P" --seed "$SEED" --intermediate 25 --fringe-factor 1 \
    -o trips.xml -r rou.xml --validate > /dev/null 2>&1
sumo -n "$NET" -r rou.xml --begin 0 --end "$T" --step-length 1 --seed "$SEED" --fcd-output fcd.xml --no-step-log true \
    --no-warnings true --time-to-teleport -1 > sumo.log 2>&1
"$PY" "$SUMO_HOME/tools/traceExporter.py" --fcd-input fcd.xml --ns2mobility-output "$F" > /dev/null 2>&1
echo "$(basename "$F") vehicles $(grep -o 'node_([0-9]*)' "$F" | sort -u | wc -l)"
rm -rf "$W"
