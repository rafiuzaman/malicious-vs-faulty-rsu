"""replay_plan.py -- exclusion lists of the replays from the decisions of the detectors (seed 42; folds 0, 4, 8 and the mixed runs).
Usage: python replay_plan.py <windows_vehicular_sims.csv> <tables dir> <replay_plan.csv> <replay_list.txt>
A list that is the same for two methods in one simulation is simulated once (column same_as)."""
import os, sys, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import detect as D
SIMS, TAB, PLAN, LIST = sys.argv[1:5]
a = pd.concat([pd.read_csv(f"{TAB}/{f}_gateway_decisions.csv.gz") for f in ("within", "mixed", "budget")], ignore_index=True)
F = D.folds_vehicular(); keep = {t for t in F if F[t] in (0, 4, 8)}
a = a[(a["seed"] == 42) & ((a["part"] == "mixed") | a["trace"].isin(keep))]
s = pd.read_csv(SIMS).set_index("sim"); A = D.ATTACKS; seen, orc, rows = {}, [], []
ex = lambda d, shift: ",".join(f"{int(r.gw)}:{int(r.t_detect + 60 + shift)}" for r in d.sort_values("gw").itertuples())
for sim in a["sim"].unique():   # perfect knowledge: every malicious RSU excluded at 70 s
    r = s.loc[sim]; mal = sorted(([int(r.suspect)] if r.cond in A else []) + ([int(r.suspect2)] if r.cond2 in A else []))
    if mal:
        e = ",".join(f"{x}:70" for x in mal); seen[(sim, e)] = "ORACLE"; orc.append(f"ORACLE {r.nodes} {r.gws} {r.speed} {r.cond} {r.cond2} {r.run} {e}")
for arm, meth, op, shift in (("XGB", "XGB (all)", "far1", 0), ("DR05", "DR rule", "p05", 0), ("P145", "P14 trust", "gw5", 0), ("DRHB5", "DR-HB rule", "gw5", 0),
                             ("XGB5", "XGB (all)", "gw5", 0), ("XGBd10", "XGB (all)", "far1", 10), ("XGBd30", "XGB (all)", "far1", 30)):
    for sim, x in a[(a["method"] == meth) & (a["op"] == op) & a["condemned"]].groupby("sim", sort=False):
        e = ex(x, shift); dup = seen.get((sim, e)); seen.setdefault((sim, e), arm); r = s.loc[sim]
        rows.append(dict(arm=arm, sim=sim, exclude=e, same_as=dup or "", line=f"{arm} {r.nodes} {r.gws} {r.speed} {r.cond} {r.cond2} {r.run} {e}", veh=r.nodes))
R = pd.DataFrame(rows); R.to_csv(PLAN, index=False); N = R[R["same_as"] == ""]
open(LIST, "w").write("# arm vehicles RSUs speed condition condition2 run exclude(RSU:time)\n" + "\n".join(orc + list(N["line"])) + "\n")
print("replays", len(orc) + len(N), "of which perfect knowledge", len(orc))
