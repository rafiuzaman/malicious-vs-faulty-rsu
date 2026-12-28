#!/bin/bash
# run_vehicular.sh LIST TRACES OUTDIR [PARALLEL] -- runs the vehicular simulations of a list.
# Line of the list: arm vehicles RSUs speed condition condition2|- run exclude|-     (lines that start with # are ignored)
#   arm is GRID for the main simulations (exclude is "-") and the name of the method for a replay (exclude is "RSU:time,...").
# NS3 = folder of ns-3.48 in which iim_gw was built in the optimized profile (see README). A finished run is skipped.
LIST=$1; export T=$(realpath "$2"); mkdir -p "$3"; export R=$(realpath "$3"); J=${4:-1}; : "${NS3:?set NS3 to the ns-3.48 folder}"
export LD_LIBRARY_PATH=$NS3/build/lib:${LD_LIBRARY_PATH:-} B=${B:-$NS3/build/scratch/ns3.48-iim_gw-optimized}
[ -x "$B" ] || { echo "program not found: $B"; exit 3; }
one() {
  a=$1; n=$2; g=$3; k=$4; c=$5; c2=$6; r=$7; ex=$8
  if [ "$c2" = - ]; then tag="v${n}_g${g}_s${k}_${c}_r${r}"; x=""; else tag="mix_v${n}_g${g}_s${k}_${c}+${c2}_r${r}"; x="--cond2=$c2"; fi
  o="$R/$a"; [ "$a" = GRID ] && o="$R"; mkdir -p "$o"; [ "$ex" = - ] || x="$x --exclude=$ex"
  grep -q SUMMARY "$o/$tag.sum" 2>/dev/null && return 0
  tr="$T/v${n}_s${k}_r${r}.tcl"; [ -s "$tr" ] || { echo "no trace $tr"; return 1; }
  nv=$(grep -o 'node_([0-9]*)' "$tr" | sort -u | wc -l)
  case $g in 2) gp="375:750;1125:750";; 4) gp="375:375;1125:375;375:1125;1125:1125";;
             6) gp="375:375;750:375;1125:375;375:1125;750:1125;1125:1125";; esac
  ms=$(awk "BEGIN{printf \"%.2f\", $k/3.6}")
  "$B" --cond=$c $x --mobility=ns2 --trace="$tr" --nodes=$nv --gw=$g --gwPos="$gp" --width=1500 --height=1500 \
     --phy=80211p --channel=nakagami --range=300 --beaconHz=10 --flowStartMin=25 --flowStartMax=30 --maxSpeed=$ms \
     --simTime=300 --run=$r --gwout="$o/$tag.csv" > "$o/$tag.out" 2>&1
  if grep -q SUMMARY "$o/$tag.out"; then grep SUMMARY "$o/$tag.out" > "$o/$tag.sum"; rm "$o/$tag.out"; echo "done $a $tag"; else echo "FAILED $a $tag"; fi
}
export -f one
grep -v '^#' "$LIST" | grep . | xargs -r -P "$J" -L 1 bash -c 'one "$@"' _
