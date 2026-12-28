"""summary.py -- summary tables of detect.py and budget.py.
Every metric is computed per trace, averaged over model seeds, then over traces; 95 % bootstrap interval over traces.
Usage: python summary.py <windows_vehicular.pkl> <windows_adhoc.pkl> <outdir> <tables dir> <part> [...]
Parts: within, mixed, budget, shifts, transfer, unseen, ablation, taskb, plain"""
import glob, os, pickle, sys
import numpy as np, pandas as pd
from scipy.stats import wilcoxon
from sklearn.metrics import roc_auc_score, average_precision_score
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import detect as D
B, SEED = 2000, 2026
ORDER = [m[0] for m in D.METHODS]


def boot(x, rng):
    x = np.asarray(x, float); x = x[~np.isnan(x)]
    if len(x) == 0:
        return np.nan, np.nan, np.nan
    b = x[rng.integers(0, len(x), (B, len(x)))].mean(1)
    return x.mean(), np.percentile(b, 2.5), np.percentile(b, 97.5)


def window_per_trace(win, W):
    y = W["y"].values; tr = W["trace"].values; rows = []
    for (m, s), d in win.groupby(["method", "seed"], sort=False):
        i = d["i"].values; yy = y[i]; ss = d["s"].values; tt = tr[i]; p = ss > d["thr_far1"].values
        for t in np.unique(tt):
            q = tt == t; a, b = yy[q], ss[q]
            r = dict(method=m, seed=s, trace=t, recall=p[q][a == 1].mean() if (a == 1).any() else np.nan, far=p[q][a == 0].mean())
            if 0 < a.sum() < len(a):
                r.update(roc_auc=roc_auc_score(a, b), pr_auc=average_precision_score(a, b))
            rows.append(r)
    return pd.DataFrame(rows).groupby(["method", "trace"]).mean(numeric_only=True).drop(columns="seed")


def gw_per_trace(g):
    g = g.copy(); g["condemned"] = g["condemned"].astype(float)
    g["cls"] = np.where(g["mal"], "gw_recall", np.where(g["cond"].isin(D.FAULTS), "gw_fc_faulty", "gw_fc_healthy"))
    k = ["op", "method", "seed", "trace"]
    a = g.pivot_table(index=k, columns="cls", values="condemned", aggfunc="mean")
    a["gw_fc_all"] = g[~g["mal"]].groupby(k)["condemned"].mean()
    a["gw_bal_acc"] = (a["gw_recall"] + 1 - a["gw_fc_all"]) / 2
    a["ttd_s"] = g[g["mal"]].groupby(k)["t_detect"].median()
    x = g[g["cond"] != "healthy"].pivot_table(index=k, columns="cond", values="condemned", aggfunc="mean")
    return a.join(x).groupby(["op", "method", "trace"]).mean()


def table(per, cols, rng):
    out = []
    for m in [x for x in ORDER if x in per.index.get_level_values("method")] + sorted(set(per.index.get_level_values("method")) - set(ORDER)):
        d = per.xs(m, level="method"); r = {"method": m, "traces": len(d)}
        for c in cols:
            if c in d:
                r[c], r[c + "_lo"], r[c + "_hi"] = boot(d[c].values, rng)
        out.append(r)
    return pd.DataFrame(out)


def holm(t):
    t = t.sort_values("p_raw").reset_index(drop=True); run = 0; a = []
    for i, p in enumerate(t["p_raw"]):
        run = max(run, min(1.0, (len(t) - i) * p)); a.append(run)
    return t.assign(p_holm=a)


def tests(per, col, ref="XGB (all)"):
    w = per[col].unstack("method"); rows = []
    for m in ORDER:
        if m == ref or m not in w:
            continue
        d = (w[ref] - w[m]).dropna(); d = d.round(12)
        p = wilcoxon(d, zero_method="wilcox", method="auto").pvalue if (d != 0).any() else 1.0
        rows.append(dict(comparison=f"{ref} vs {m}", n=len(d), mean_diff=d.mean(), median_diff=d.median(), wins=int((d > 0).sum()),
                         ties=int((d == 0).sum()), losses=int((d < 0).sum()), p_raw=p))
    return holm(pd.DataFrame(rows))


def show(t, cols):
    x = pd.DataFrame({"method": t["method"]})
    for c in cols:
        if c in t:
            x[c] = [f"{a:.3f} [{l:.3f}, {h:.3f}]" if a == a else "-" for a, l, h in zip(t[c], t[c + "_lo"], t[c + "_hi"])]
    print(x.to_string(index=False), flush=True)


def load(files):
    return [pickle.load(open(f, "rb")) for f in files]


def standard(name, rs, W, part, tab, rng, test=False, verbose=True):
    """rs: list of evaluate() results. Writes per-trace values, tables and tests."""
    win = pd.concat([r[0][part] for r in rs if part in r[0]], ignore_index=True); gw = pd.concat([r[1][r[1]["part"] == part] for r in rs], ignore_index=True)
    pw = window_per_trace(win, W); pg = gw_per_trace(gw); full = None
    for op in ("far1", "p05"):
        p = pg.xs(op, level="op"); p = p.join(pw) if op == "far1" else p
        p.to_csv(f"{tab}/{name}_{op}_per_trace.csv")
        t = table(p, ["roc_auc", "pr_auc", "recall", "far", "gw_recall", "gw_fc_healthy", "gw_fc_faulty", "gw_fc_all", "gw_bal_acc", "ttd_s"] + D.FAULTS + D.ATTACKS, rng)
        t.to_csv(f"{tab}/{name}_{op}.csv", index=False)
        if verbose:
            print(f"\n== {name}, operating point {op}, {p.index.get_level_values('trace').nunique()} traces")
            show(t, (["roc_auc", "pr_auc"] if op == "far1" else []) + ["gw_recall", "gw_fc_healthy", "gw_fc_faulty", "gw_bal_acc"])
            if op == "far1" or test:
                print(t[["method"] + [c for c in D.FAULTS + D.ATTACKS if c in t]].round(2).to_string(index=False))
        if test:
            q = tests(p, "gw_bal_acc"); q.to_csv(f"{tab}/{name}_{op}_tests.csv", index=False)
            print("\n-- paired tests on gateway-level balanced accuracy", "(primary)" if op == "far1" else "(descriptive)"); print(q.round(4).to_string(index=False))
    gw.to_csv(f"{tab}/{name}_gateway_decisions.csv.gz", index=False)


def budget(g, tab):
    """Tables of the second operating point from the RSU decisions of budget.py."""
    rng = np.random.default_rng(SEED)
    for part in ("main", "mixed"):
        p = gw_per_trace(g[g["part"] == part]).xs("gw5", level="op")
        table(p, ["gw_recall", "gw_fc_healthy", "gw_fc_faulty", "gw_fc_all", "gw_bal_acc", "ttd_s"] + D.FAULTS + D.ATTACKS, rng).to_csv(f"{tab}/budget_{part}.csv", index=False)
        if part == "main":
            tests(p, "gw_bal_acc").to_csv(f"{tab}/budget_main_tests.csv", index=False)
    g.to_csv(f"{tab}/budget_gateway_decisions.csv.gz", index=False)


def main():
    wv, wp, out, tab, parts = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4], sys.argv[5:]
    os.makedirs(tab, exist_ok=True); rng = np.random.default_rng(SEED); V = D.prep(wv); f9 = range(9)
    if "within" in parts:
        standard("within", [x[0] for x in load([f"{out}/within_{f}.pkl" for f in f9])], V, "main", tab, rng, test=True)
        c = pd.concat([pd.DataFrame(x[0][2]) for x in load([f"{out}/within_{f}.pkl" for f in f9])])
        c = c[c["part"] == "main"].groupby("method")[["fit_s", "pred_ms_per_1k"]].mean(); c.to_csv(f"{tab}/within_cost.csv"); print(c.round(2).to_string())
    if "mixed" in parts:
        standard("mixed", [x[0] for x in load([f"{out}/within_{f}.pkl" for f in f9])], V, "mixed", tab, rng)
    if "budget" in parts:
        budget(pd.read_pickle(f"{out}/budget.pkl"), tab)
    if "shifts" in parts:
        standard("shift_speed", load([f"{out}/shift_speed.pkl"]), V, "main", tab, rng); standard("shift_density", load([f"{out}/shift_density.pkl"]), V, "main", tab, rng)
        standard("shift_rsu", load([f"{out}/shift_rsu_{r}.pkl" for r in (1, 2, 3)]), V, "main", tab, rng)
    if "transfer" in parts or "plain" in parts:
        P = D.prep(wp)
        P = P if "plain" in parts or "transfer" in parts else None
    if "transfer" in parts:
        standard("transfer_plain_to_veh", load([f"{out}/transfer_plain_to_veh.pkl"]), V, "main", tab, rng)
        standard("transfer_veh_to_plain", load([f"{out}/transfer_veh_to_plain.pkl"]), P, "main", tab, rng)
    if "plain" in parts:
        standard("plain", load([f"{out}/plain_{f}.pkl" for f in f9]), P, "main", tab, rng, test=True)
    if "ablation" in parts:
        standard("ablation", load([f"{out}/ablation_{f}.pkl" for f in f9]), V, "main", tab, rng)
    if "unseen" in parts:
        g = pd.concat(load([f"{out}/unseen_{f}.pkl" for f in f9])); g = g[(g["op"] == "far1") & (g["cond"] == g["removed"])]
        g.to_csv(f"{tab}/unseen_gateway_decisions.csv.gz", index=False)
        p = g.assign(condemned=g["condemned"].astype(float)).groupby(["method", "removed", "trace"])["condemned"].mean().unstack("trace")
        t = pd.DataFrame([dict(method=m, removed=c, **dict(zip(("rate", "lo", "hi"), boot(r.values, rng)))) for (m, c), r in p.iterrows()])
        t.to_csv(f"{tab}/unseen.csv", index=False); print("\n== unseen condition: share of its RSUs condemned"); print(t.round(3).to_string(index=False))
    if "taskb" in parts:
        t = pd.DataFrame(sum(load([f"{out}/taskb_{f}.pkl" for f in f9]), []))
        for m, d in t.groupby("method"):
            a, l, h = boot(d.groupby("trace")["macro_f1"].mean().values, rng); cm = sum(d["cm"]) / 3
            print(f"\n== three classes {m}: macro-F1 {a:.3f} [{l:.3f}, {h:.3f}]; rows true healthy, faulty, malicious\n", (cm / cm.sum(1, keepdims=True)).round(3))
        t.drop(columns="cm").to_csv(f"{tab}/taskb.csv", index=False)


if __name__ == "__main__":
    main()
