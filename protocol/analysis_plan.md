# Analysis plan

The text below was written on the dates given in the headings. For this package, the names of internal files and machines were
replaced by descriptions; nothing else was changed. The manuscript calls the operating point that was added on 23 December,
06:00, the "second operating point". The breakdown of the delivery results by the number of RSUs was added after the results
were seen. "Plain IIM" is the ordinary mobile ad hoc network with fixed gateways, "DR-HB" the heartbeat rule, "P14 trust" the trust
score and "ORACLE" perfect knowledge.

## Analysis plan fixed on 23 December 2026, 03:10 (IST), before any detection result of the vehicular simulations was computed
All 1,113 simulations were complete (three machines; five runs done on two machines have byte-identical CSV files).
Changes from the plan of the earlier study in an ordinary ad hoc network ("v1", "plain IIM"), each with its reason:
- **Independent unit = mobility trace** (vehicles, speed limit, run; 27 traces), not the network instance. The three RSU
  counts share one SUMO trace, so the v1 rule (split by instance) would put the same vehicle movement in training and test.
- **Nested 9-fold cross-validation by trace** instead of one 60/20/20 split: with 27 traces, one split would test on 5 or 6
  only. Each fold holds three traces that differ in vehicles, speed and run (Latin square); validation is the next fold,
  training the other seven. Tuning, threshold and (k, m) use training and validation only. Every simulation is tested once.
- **Summary**: every metric is computed per trace, averaged over model seeds 42-44, then over the 27 traces, with a 95 %
  bootstrap interval that resamples traces (2,000 resamples, seed 2026). Pooled AUCs over folds are not used, because the
  scores of different folds are not on one scale.
- **One more baseline, the heartbeat-corrected delivery rule** (DR-HB): score = heartbeat return ratio minus delivery ratio,
  clipped to 0-1. It is the simplest rule that uses the wired-side information that separates a lossy backhaul from
  deliberate dropping (comparison with the simplest rule that has the same information).
- **Primary paired test**: XGB (all) against each other method on gateway-level balanced accuracy per trace (1 %
  false-alarm operating point, mean over seeds), Wilcoxon signed-rank over 27 traces, Holm over the 10 comparisons.
- **Shifts**: speed 30, 50 -> 70 km/h and density 50, 100 -> 150 vehicles: 14 source traces for training, 4 for validation,
  all 9 target traces for test. RSU count 2, 4 -> 6: rotated over the run number, so that no trace is in both sides.
- **Mixed runs**: each is scored by the fold whose test part holds its trace.
- **Unseen fault or attack and ablation**: within the same folds with the tuned settings of the fold; unseen with seed 42.
- **Transfer between environments**: trained on plain IIM (v1, 75/25 of its groups), tested on all vehicular traces, and the
  reverse. The within-setting result of v1 is recomputed with this protocol (36 groups of nodes, speed, run; 9 folds) so
  that both settings are measured in the same way; the v1 figures of 10 Dec stay on record.
- **Network-impact replays** (1,000 or so runs): test folds 0, 4 and 8 (nine traces, one for each
  pair of vehicles and speed; 351 simulations) and the 60 mixed runs, seed 42. Arms: delivery rule at 0.5 (usual practice), DR-HB
  and P14 trust at 1 %, XGB (all) at 1 %, ORACLE (each malicious RSU excluded at 70 s). XGB (all) again with the
  announcement 10 s and 30 s later. Identical exclusion lists of the same simulation are run once. The grid runs serve
  as the no-exclusion arm (same simulator, same counters).
  Primary test: per trace, mean delivery ratio after the attack starts over its simulations; XGB (all) against the three rules,
  Wilcoxon over 9 traces, Holm over 3. Everything else is descriptive.

## Changes made on 23 December, 06:00 (IST), after the first detection results and before any detector replay was run
- At the 1 % window threshold the two delivery rules condemn nothing (their threshold saturates at a loss of 100 %, because an
  honest RSU can also have a window with no delivery). A third operating point was added for the rules, LR (all) and XGB (all):
  threshold and (k, m) with the highest RSU-level recall on validation among those that condemn at most 5 % of the
  non-malicious RSUs. The planned 1 % results stay the primary ones; this one is reported as an added, fairer comparison.
- Replay arms: the planned DR-HB and P14 arms at 1 % are replaced by the same rules at the added operating point (DRHB5,
  P145), since DR-HB at 1 % would equal no exclusion. The delivery rule at 0.5 (DR05) and XGB (all) at 1 % (XGB) stay as planned.
  XGB (all) at the added operating point (XGB5) is also replayed. The primary test keeps its form: XGB against DR05, DRHB5 and P145.
- 1,248 detector replays after removing identical exclusion lists, plus 222 ORACLE replays. Order: ORACLE, XGB, DR05, P145,
  DRHB5, XGB5, then the 10-s and 30-s announcement delays.
