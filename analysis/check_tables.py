"""check_tables.py -- quick check without training (about one minute): rebuilds the RSU-level numbers of the detection tables from
the saved decisions, and the delivery tables from the summary lines of the simulations, and compares them with results/.
Usage: python check_tables.py <root of the package>"""
import glob, os, re, subprocess, sys, tarfile, tempfile
import numpy as np, pandas as pd
A = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, A)
import detect as D, summary as S
ROOT = sys.argv[1]; T = f"{ROOT}/results/detection"; bad = 0; n = 0


def report(name, diff):
    global bad, n
    n += 1; bad += not diff < 1e-9; print(f"{name:42s} largest difference {diff:.1e}", "" if diff < 1e-9 else "  <-- DIFFERENT")


COL = ["gw_recall", "gw_fc_healthy", "gw_fc_faulty", "gw_fc_all", "gw_bal_acc", "ttd_s"] + D.FAULTS + D.ATTACKS
def compare(per, table):
    t = pd.read_csv(table).set_index("method"); m = per.groupby("method").mean(); c = [x for x in COL if x in t and x in m]
    d = (m.loc[t.index, c] - t[c]).abs().values
    assert (np.isnan(m.loc[t.index, c].values) == np.isnan(t[c].values)).all()
    return float(np.nanmax(d))


for f in sorted(glob.glob(f"{T}/*_gateway_decisions.csv.gz")):
    name = os.path.basename(f).replace("_gateway_decisions.csv.gz", ""); g = pd.read_csv(f)
    if name == "unseen":
        u = pd.read_csv(f"{T}/unseen.csv").set_index(["method", "removed"])["rate"]
        r = g.assign(condemned=g["condemned"].astype(float)).groupby(["method", "removed", "trace"])["condemned"].mean().groupby(["method", "removed"]).mean()
        report("unseen", float((r - u).abs().max())); continue
    for part, d in (g.groupby("part") if name == "budget" else [("", g)]):
        p = S.gw_per_trace(d)
        for op in p.index.get_level_values("op").unique():
            file = f"budget_{part}" if name == "budget" else f"{name}_{op}"; report(file, compare(p.xs(op, level="op"), f"{T}/{file}.csv"))
with tempfile.TemporaryDirectory() as w:
    tarfile.open(f"{ROOT}/data/observations_vehicular.tar.gz").extractall(w, filter="data")
    subprocess.run([sys.executable, f"{A}/delivery.py", f"{ROOT}/data/replays/replay_summaries.txt", f"{w}/vehicular", f"{ROOT}/data/replays/replay_plan.csv", f"{w}/out"], check=True, stdout=subprocess.DEVNULL)
    for f in sorted(glob.glob(f"{ROOT}/results/delivery/*.csv")):
        x, y = pd.read_csv(f), pd.read_csv(f"{w}/out/{os.path.basename(f)}"); num = x.select_dtypes("number").columns
        assert x.drop(columns=num).equals(y.drop(columns=num)), f
        report("delivery/" + os.path.basename(f), float(np.nanmax((x[num] - y[num]).abs().values)))
print(f"{n} tables compared, {bad} different"); sys.exit(bad > 0)
