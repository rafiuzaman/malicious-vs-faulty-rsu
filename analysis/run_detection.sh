#!/bin/bash
# run_detection.sh <folder with observations_*.tar.gz> <workdir> -- the whole detection study (about ten hours on two CPU cores).
# The calls of summary.py are the original ones: the bootstrap intervals depend on which parts share a call.
set -e
A=$(cd "$(dirname "$0")" && pwd); D=$(realpath "$1"); mkdir -p "$2"; cd "$2"; PY=${PYTHON:-python3}
for o in vehicular adhoc; do tar xzf "$D/observations_$o.tar.gz"; $PY "$A/features.py" $o windows_$o.pkl; done
W="windows_vehicular.pkl windows_adhoc.pkl"
$PY "$A/detect.py" $W run within
$PY "$A/budget.py" $W run
$PY "$A/detect.py" $W run unseen ablation taskb shifts transfer plain
for parts in "within mixed" budget "mixed unseen" ablation taskb "shifts transfer" plain; do $PY "$A/summary.py" $W run tables $parts; done
$PY "$A/replay_plan.py" windows_vehicular_sims.csv tables replay_plan.csv list_replays.txt
$PY "$A/check_independent.py" windows_vehicular.pkl run tables checks
