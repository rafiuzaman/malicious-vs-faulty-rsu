"""budget.py -- second operating point of the paper (added after the first results were seen; reported as such).
The 1 % window threshold saturates for the two delivery rules (a lossless RSU can still show windows with no delivery), so
they condemn nothing there. Here every method gets the threshold AND (k, m) with the highest gateway-level recall on
validation among those that condemn at most 5 % of non-malicious RSUs on validation. Same folds, same tuned settings.
Run it after the stage "within" of detect.py.
Usage: python budget.py <windows_vehicular.pkl> <windows_adhoc.pkl> <outdir>"""
import os; os.environ["OMP_NUM_THREADS"] = "1"
import pickle, sys, numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import detect as D
M = [m for m in D.METHODS if m[0] in ("DR rule", "DR-HB rule", "P14 trust", "LR (all)", "XGB (all)")]
V = D.prep(sys.argv[1]); X = V[V["mixed"]]; V = V[~V["mixed"]]; F = D.folds_vehicular(); fo = V["trace"].map(F); xf = X["trace"].map(F); out = []


def pick(va, sv):
    """Same rule as D.gateway_level, computed for all thresholds at once (every RSU has the same number of windows)."""
    n = va.groupby("_gkey", sort=False).size(); assert n.nunique() == 1; n = int(n.iloc[0])
    A = sv.reshape(-1, n); mal = va.groupby("_gkey", sort=False)["wcond"].last().isin(D.ATTACKS).values; best, b = (-1, 0, 0), None
    for thr in np.unique(np.quantile(sv, np.linspace(0.5, 0.999, 150))):
        cs = np.concatenate([np.zeros((len(A), 1), int), np.cumsum(A > thr, axis=1)], axis=1); i = np.arange(1, n + 1)
        for k, m in D.KM:
            c = ((cs[:, i] - cs[:, np.maximum(i - m, 0)]) >= k).any(axis=1); fc = c[~mal].mean()
            if fc <= D.GW_FC_BUDGET:
                key = (c[mal].mean(), -fc, -m)
                if key > best:
                    best, b = key, (thr, (k, m))
    g = D.gateway_level(va, sv, b[0], *b[1]); assert abs(g.loc[g["mal"], "condemned"].mean() - best[0]) < 1e-12  # agrees with the main code
    return b, best


for f in range(9):
    tr, va, te = V[~fo.isin([f, (f + 1) % 9])], V[fo == (f + 1) % 9], V[fo == f]; P = pickle.load(open(f"{sys.argv[3]}/within_{f}.pkl", "rb"))[1]
    for lab, kind, cols in M:
        for seed in (D.SEEDS if kind == "XGB" else [42]):
            mdl = D.make(kind, P[lab], seed).fit(tr[cols].values, tr["y"].values) if kind in D.GRIDS else None
            (thr, km), key = pick(va, D.score(kind, mdl, va, cols, seed))
            for part, d in (("main", te), ("mixed", X[xf == f])):
                if len(d):
                    out.append(D.gateway_level(d, D.score(kind, mdl, d, cols, seed), thr, *km).assign(part=part, method=lab, seed=seed, op="gw5", thr=thr, k=km[0], m=km[1]))
            print(f, lab, seed, "thr %.3f" % thr, km, "val recall %.3f fc %.3f" % (key[0], -key[1]), flush=True)
pd.concat(out, ignore_index=True).to_pickle(f"{sys.argv[3]}/budget.pkl")
