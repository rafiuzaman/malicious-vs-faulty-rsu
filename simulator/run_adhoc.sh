#!/bin/bash
# run_adhoc.sh LIST OUTDIR [PARALLEL] -- runs the simulations of the ordinary mobile ad hoc network (802.11b, random waypoint).
# Line of the list: nodes gateways max_speed condition condition2|- run
LIST=$1; mkdir -p "$2"; export R=$(realpath "$2"); J=${3:-1}; : "${NS3:?set NS3 to the ns-3.48 folder}"
export LD_LIBRARY_PATH=$NS3/build/lib:${LD_LIBRARY_PATH:-} B=${B:-$NS3/build/scratch/ns3.48-iim_gw-optimized}
one() {
  n=$1; g=$2; s=$3; c=$4; c2=$5; r=$6
  if [ "$c2" = - ]; then tag="n${n}_gw${g}_v${s}_${c}_r${r}"; x=""; else tag="mix_n${n}_gw${g}_v${s}_${c}+${c2}_r${r}"; x="--cond2=$c2"; fi
  grep -q SUMMARY "$R/$tag.sum" 2>/dev/null && return 0
  "$B" --nodes=$n --gw=$g --maxSpeed=$s --cond=$c $x --run=$r --simTime=300 --gwout="$R/$tag.csv" > "$R/$tag.out" 2>&1
  if grep -q SUMMARY "$R/$tag.out"; then grep SUMMARY "$R/$tag.out" > "$R/$tag.sum"; rm "$R/$tag.out"; echo "done $tag"; else echo "FAILED $tag"; fi
}
export -f one
grep -v '^#' "$LIST" | grep . | xargs -r -P "$J" -L 1 bash -c 'one "$@"' _
