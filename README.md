# Malicious or faulty? Roadside units in vehicular Internet access

Simulator, vehicle traces, data, programs and results of the paper *Detecting Malicious Roadside Units in Vehicular Internet Access and the Delivery Cost of Excluding Them* (manuscript).

**Questions.** Can a malicious roadside unit (RSU) be told apart from one that is only faulty? Do the vehicles deliver more packets when they stop using the RSUs that a detector condemns?

**Answer in short.** With all methods tuned for the same limit on wrong decisions, gradient boosting reaches a balanced accuracy of 0.959 on unseen vehicle traces, and rules based on delivery and trust stay below 0.78. An attacker that copies a lossy link cannot be told apart from it. Over all attacks, even perfect knowledge of the attacker lowers packet delivery by 4.7 points with two RSUs and raises it by 2.9 points with six. The results hold for simulated 802.11p networks on a regular street grid.

## Contents

| Path | Content |
|---|---|
| `simulator/iim_gw.cc` | Scenario program for ns-3.48 |
| `simulator/make_traces.sh`, `run_vehicular.sh`, `run_adhoc.sh` | Vehicle traces with SUMO, vehicular simulations and replays, simulations of the ordinary ad hoc network |
| `simulator/list_*.txt` | The 1,113 vehicular simulations, the 1,470 replays and the 1,464 ad hoc simulations |
| `data/traces/` | 27 vehicle traces (ns-2 format) and the three street networks |
| `data/observations_vehicular.tar.gz` | Observations of every vehicular simulation: `.csv` with one row per RSU and 10-s window, `.sum` with the summary line |
| `data/observations_adhoc.tar.gz` | The same for the ordinary ad hoc network |
| `data/replays/` | Summary line of each of the 1,470 replays, and the exclusion lists. The 10-s observations of the replays are not included; the paper does not use them |
| `data/folds_vehicular.json` | Fold of every vehicle trace |
| `analysis/` | Programs for features, detection, tables, delivery, figures and checks |
| `results/detection/` | Tables, values per trace, and the decision for every RSU, method and seed |
| `results/delivery/` | Packet delivery of every simulation and method, and the tables |
| `results/checks/` | Second program for the main detector, and training with shuffled labels |
| `protocol/analysis_plan.md` | Plan written before the detection results, and the later changes |
| `figures/` | Figures of the paper |

## Quick check without training (under one minute)

```
pip install -r requirements.txt
python analysis/check_tables.py .
```

It rebuilds the RSU-level numbers of the detection tables from the saved decisions and the delivery tables from the simulation summaries, and compares them with `results/`. ROC-AUC, PR-AUC and other window-level values need the trained models (next section).

Figures: unpack `data/traces/v100_s30_r1.tcl.gz`, then `python analysis/figures.py results v100_s30_r1.tcl figures_new`. The interval bars of Fig. 6c can differ slightly from the paper, because they come from a new bootstrap sample.

## Repeat the detection study (about ten hours on two CPU cores)

```
bash analysis/run_detection.sh data work
python analysis/delivery.py data/replays/replay_summaries.txt work/vehicular data/replays/replay_plan.csv delivery_new
```

## Repeat the simulations

1. Copy `simulator/iim_gw.cc` to the `scratch` folder of ns-3.48, configure with `./ns3 configure -d optimized` and build with `./ns3 build iim_gw`.
2. Unpack the traces: `gunzip -k data/traces/*.tcl.gz`. To make new ones, use `simulator/make_traces.sh` with SUMO 1.28.
3. `NS3=<ns-3.48 folder> bash simulator/run_vehicular.sh simulator/list_vehicular.txt data/traces out 2`
4. Replays: the same with `simulator/list_replays.txt`. Ad hoc network: `simulator/run_adhoc.sh` with `simulator/list_adhoc.txt`.

One simulation with 50 vehicles usually takes a few minutes on one core, and one with 150 vehicles about 50 minutes.

The runs of the paper were made with a longer version of `iim_gw.cc`, in an ns-3.48 tree whose AODV module had an extra option that was switched off. Options that this paper does not use were removed here. The published file, built with unmodified ns-3.48, was compared on ten simulations (eight vehicular ones with different conditions, one replay, one ad hoc). The observations and the summary values were identical.

## Names used in the files

- **Conditions.** Faults: `lossy10`, `lossy30` (lossy link), `slow` (slow link), `overload` (radio overload), `leave` (power-off), `flaky` (intermittent link). Attacks: `blackhole`, `selective`, `onoff`, `advflood` (advert flood), `attract` (attraction), `mimic` (fault mimic).
- **Files.** `v100_g4_s50_onoff_r2`: 100 vehicles, 4 RSUs, 50 km/h limit, condition, run 2. `mix_..._slow+blackhole_...`: one faulty and one malicious RSU. In the code, an RSU is a gateway (`gw`).
- **Methods.** `DR rule` delivery rule, `DR-HB rule` heartbeat rule, `P14 trust` trust score, `(all)` vehicle-side and wired-side features, `(MANET)` vehicle-side features only.
- **Operating points.** `far1` first operating point (1% of the validation windows flagged), `gw5` and `budget` second operating point (at most 5% of the non-malicious RSUs condemned), `p05` score threshold 0.5.
- **Replays.** `NONE` no exclusion, `ORACLE` perfect knowledge, `XGB` XGBoost at the first and `XGB5` at the second operating point, `XGBd10` and `XGBd30` announced 10 s or 30 s later, `DR05` delivery rule at 0.5, `DRHB5` heartbeat rule and `P145` trust score at the second operating point.
- **Delivery.** `pdrA` packet delivery ratio of the packets sent after 60 s, when the fault or attack starts.
- **Tables.** `plain` and `adhoc` mean the ordinary ad hoc network. `_lo` and `_hi` are 95% bootstrap intervals over traces.

AI tools were used to assist with the programming and the analysis.

## License

Programs (`simulator/`, `analysis/`): GNU General Public License, version 2 only, like ns-3 (`LICENSE`). Data, results, figures and protocol: CC BY 4.0 (`LICENSE-DATA.md`).
