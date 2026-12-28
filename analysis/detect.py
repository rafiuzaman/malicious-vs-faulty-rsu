"""detect.py -- training and testing of the detectors (protocol/analysis_plan.md).

Usage: python detect.py <windows_vehicular.pkl> <windows_adhoc.pkl> <outdir> <stage> [<stage> ...]
Stages: within, mixed (part of within), unseen, ablation, taskb, shifts, transfer, plain.   Restartable per fold.

Unit: one RSU (gateway) in one 10-s window from t = 70 s. Independent unit: the mobility trace (vehicles, speed, run).
Nested 9-fold cross-validation by trace: test = fold f, validation = fold f+1, training = the other seven.
"""
import json, os, pickle, sys, time, warnings
import numpy as np, pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier
from sklearn.neural_network import MLPClassifier
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.metrics import average_precision_score, confusion_matrix, f1_score
from xgboost import XGBClassifier

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from features import ALL, MANET_ONLY, PEER, BURST, ADVERT, PEER_ADVERT, WIRED_BASED
warnings.filterwarnings("ignore")
SEEDS, SPLIT_SEED, T0 = [42, 43, 44], 2026, 70
KM = [(1, 1), (2, 2), (2, 3), (3, 3), (3, 4), (3, 5), (4, 4), (4, 5), (5, 6), (6, 6)]
GW_FC_BUDGET = 0.05
FAULTS = ["lossy10", "lossy30", "slow", "overload", "leave", "flaky"]
ATTACKS = ["blackhole", "selective", "onoff", "advflood", "attract", "mimic"]
GRIDS = {
    "LR": [dict(C=c) for c in (0.01, 0.1, 1, 10)],
    "RF": [dict(max_depth=d, min_samples_leaf=l) for d in (None, 12) for l in (1, 5)],
    "XGB": [dict(max_depth=d, learning_rate=lr) for d in (4, 6) for lr in (0.05, 0.1)],
    "MLP": [dict(hidden_layer_sizes=h, alpha=a) for h in ((64,), (128, 64)) for a in (1e-4, 1e-3)],
}
METHODS = [("DR rule", "rule_dr", None), ("DR-HB rule", "rule_hb", None), ("P14 trust", "rule_p14", None),
           ("Random", "random", None), ("LR (all)", "LR", ALL),
           ("RF (MANET)", "RF", MANET_ONLY), ("XGB (MANET)", "XGB", MANET_ONLY), ("MLP (MANET)", "MLP", MANET_ONLY),
           ("RF (all)", "RF", ALL), ("XGB (all)", "XGB", ALL), ("MLP (all)", "MLP", ALL)]


def make(kind, p, seed, n_classes=2):
    if kind == "LR":
        return make_pipeline(StandardScaler(), LogisticRegression(C=p["C"], max_iter=2000))
    if kind == "RF":
        return RandomForestClassifier(n_estimators=300, n_jobs=-1, random_state=seed, **p)
    if kind == "XGB":
        kw = dict(objective="multi:softprob", num_class=3) if n_classes == 3 else dict(eval_metric="logloss")
        return XGBClassifier(n_estimators=300, subsample=0.8, colsample_bytree=0.8, n_jobs=2, random_state=seed,
                             tree_method="hist", **kw, **p)
    return make_pipeline(StandardScaler(), MLPClassifier(max_iter=300, early_stopping=True, random_state=seed, **p))


def score(kind, model, w, cols, seed):
    if kind == "rule_dr":
        return 1.0 - np.clip(w["dr"].values, 0, 1)
    if kind == "rule_hb":
        return w["dr_hb"].values
    if kind == "rule_p14":
        return 1.0 - w["trust_p14"].values
    if kind == "random":
        return np.random.default_rng(seed + 7).random(len(w))
    return model.predict_proba(w[cols].values)[:, 1]


def thr_at_far(s, y, far=0.01):
    return float(np.quantile(np.sort(s[y == 0]), 1 - far, method="higher"))


def gateway_level(w, s, thr, k, m):
    """Condemn a gateway when k of its last m windows exceed thr; one row per (sim, gw). w sorted by (sim, gw, time)."""
    hit = (np.asarray(s) > thr).astype(np.int32)
    cs = np.concatenate([[0], np.cumsum(hit)]); i = np.arange(len(hit))
    lo = i + 1 - np.minimum(w["_gpos"].values + 1, m)
    d = pd.DataFrame({"_gkey": w["_gkey"].values, "c": (cs[i + 1] - cs[lo]) >= k, "time": w["time"].values})
    g = w.groupby("_gkey", sort=False).agg(sim=("sim", "first"), trace=("trace", "first"), gw=("gw", "first"),
                                           role=("role", "first"), cond=("wcond", "last"))
    g["condemned"] = d.groupby("_gkey", sort=False)["c"].max()
    g["t_detect"] = d[d["c"]].groupby("_gkey")["time"].min().reindex(g.index) - 60
    g["mal"] = g["cond"].isin(ATTACKS)
    return g.reset_index(drop=True)


def select_km(va, sv, thr):
    rows = []
    for km in KM:
        g = gateway_level(va, sv, thr, *km)
        rows.append((km, g.loc[g["mal"], "condemned"].mean(), g.loc[~g["mal"], "condemned"].mean()))
    ok = [r for r in rows if r[2] <= GW_FC_BUDGET]
    if ok:
        return max(ok, key=lambda r: (r[1], -r[2], -r[0][1]))[0]
    return min(rows, key=lambda r: (r[2], -r[1]))[0]


def tune(kind, cols, tr, va):
    best, bp = -1, None
    for p in GRIDS[kind]:
        v = average_precision_score(va["y"].values, make(kind, p, 42).fit(tr[cols].values, tr["y"].values)
                                    .predict_proba(va[cols].values)[:, 1])
        if v > best:
            best, bp = v, p
    return bp, best


def evaluate(tr, va, tests, methods, params, seeds, log, tag):
    """Fit on tr, choose thresholds and (k, m) on va, score every part in tests ({name: windows}).
    Returns window scores {name: DataFrame} and gateway decisions."""
    win = {n: [] for n in tests}; gws = []; cost = []
    for label, kind, cols in methods:
        if kind in GRIDS and label not in params:
            params[label], v = tune(kind, cols, tr, va)
            log(f"  {tag} {label}: {params[label]} val PR-AUC {v:.3f}")
        for seed in (seeds if kind in GRIDS or kind == "random" else seeds[:1]):
            t0 = time.time()
            model = make(kind, params[label], seed).fit(tr[cols].values, tr["y"].values) if kind in GRIDS else None
            fit = time.time() - t0
            sv = score(kind, model, va, cols, seed)
            ops = []
            for op, thr in (("far1", thr_at_far(sv, va["y"].values)), ("p05", 0.5)):
                ops.append((op, thr, select_km(va, sv, thr)))
            for name, te in tests.items():
                t1 = time.time(); st = score(kind, model, te, cols, seed); pr = time.time() - t1
                win[name].append(pd.DataFrame({"method": label, "seed": seed, "i": te.index.values, "s": st,
                                               "thr_far1": ops[0][1]}))
                for op, thr, km in ops:
                    gws.append(gateway_level(te, st, thr, *km).assign(part=name, method=label, seed=seed, op=op, thr=thr,
                                                                      k=km[0], m=km[1]))
                cost.append(dict(part=name, method=label, seed=seed, fit_s=fit, pred_ms_per_1k=1e6 * pr / max(len(te), 1),
                                 n_train=len(tr), n_test=len(te)))
    return {n: pd.concat(v, ignore_index=True) for n, v in win.items()}, pd.concat(gws, ignore_index=True), cost


def prep(path):
    w = pd.read_pickle(path); w = w[w["time"] >= T0].copy()
    w["trace"] = w["nodes"].astype(str) + "_" + w["speed"].astype(str) + "_" + w["run"].astype(str)
    w = w.sort_values(["sim", "gw", "time"]).reset_index(drop=True)
    w["_gkey"] = w["sim"] + "|" + w["gw"].astype(str); w["_gpos"] = w.groupby("_gkey").cumcount().values
    return w


def folds_vehicular():
    """Latin-square folds: every fold holds three traces that differ in vehicles, speed and run."""
    V, S = [50, 100, 150], [30, 50, 70]
    return {f"{V[v]}_{S[s]}_{r + 1}": 3 * ((s - v) % 3) + (r - v) % 3 for v in range(3) for s in range(3) for r in range(3)}


def folds_plain(w):
    g = np.array(sorted(w["trace"].unique())); np.random.default_rng(SPLIT_SEED).shuffle(g)
    return {t: i % 9 for i, t in enumerate(g)}


def cached(path, fn):
    if os.path.exists(path):
        return pickle.load(open(path, "rb"))
    r = fn(); pickle.dump(r, open(path + ".part", "wb")); os.replace(path + ".part", path); return r


def main():
    wv, wp, out, stages = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
    os.makedirs(out, exist_ok=True)

    def log(m):
        line = time.strftime("%F %H:%M:%S ") + m
        print(line, flush=True); open(os.path.join(out, "log.txt"), "a").write(line + "\n")
    V = prep(wv); M = V[~V["mixed"]]; X = V[V["mixed"]]
    F = folds_vehicular(); assert set(F) == set(M["trace"]) and np.bincount(list(F.values())).tolist() == [3] * 9
    fold = M["trace"].map(F); xf = X["trace"].map(F)
    json.dump(F, open(os.path.join(out, "folds_vehicular.json"), "w"), indent=1)
    log(f"stages {stages}; windows {len(V)} (main {len(M)}, mixed {len(X)}); simulations {V['sim'].nunique()}; "
        f"traces {M['trace'].nunique()}; malicious share {M['y'].mean():.3f}")

    def parts(f):
        return M[~fold.isin([f, (f + 1) % 9])], M[fold == (f + 1) % 9], M[fold == f]

    def within(f):
        tr, va, te = parts(f); params = {}
        r = evaluate(tr, va, {"main": te, "mixed": X[xf == f]} if (xf == f).any() else {"main": te}, METHODS, params, SEEDS, log, f"fold {f}")
        log(f"within fold {f} done"); return r, params

    def params_of(f):
        return pickle.load(open(os.path.join(out, f"within_{f}.pkl"), "rb"))[1]
    if "within" in stages:
        for f in range(9):
            cached(os.path.join(out, f"within_{f}.pkl"), lambda: within(f))
    sub = [m for m in METHODS if m[0] in ("XGB (all)", "RF (all)")]
    if "unseen" in stages:
        for f in range(9):
            def go():
                tr, va, te = parts(f); res = []
                for c in FAULTS + ATTACKS:
                    cut = lambda d: d[~d["sim"].str.contains(f"_{c}_r")]
                    _, g, _ = evaluate(cut(tr), cut(va), {"main": te[te["sim"].str.contains(f"_{c}_r")]}, sub, dict(params_of(f)), [42], log, "")
                    res.append(g.assign(removed=c))
                log(f"unseen fold {f} done"); return pd.concat(res)
            cached(os.path.join(out, f"unseen_{f}.pkl"), go)
    if "ablation" in stages:
        groups = {"-peer": set(PEER), "-burst": set(BURST), "-advert": set(ADVERT) | set(PEER_ADVERT)}
        for f in range(9):
            def go():
                tr, va, te = parts(f); P = params_of(f); ms, ps = [], {}
                for gname, drop in groups.items():
                    for kind in ("XGB", "RF"):
                        ms.append((f"{kind} (all {gname})", kind, [c for c in ALL if c not in drop])); ps[ms[-1][0]] = P[f"{kind} (all)"]
                r = evaluate(tr, va, {"main": te}, ms, ps, SEEDS, log, ""); log(f"ablation fold {f} done"); return r
            cached(os.path.join(out, f"ablation_{f}.pkl"), go)
    if "taskb" in stages:
        for f in range(9):
            def go():
                tr, va, te = parts(f); P = params_of(f); rows = []
                for kind in ("XGB", "RF"):
                    for seed in SEEDS:
                        pr = make(kind, P[f"{kind} (all)"], seed, 3).fit(tr[ALL].values, tr["y3"].values).predict(te[ALL].values)
                        for t, ix in te.groupby("trace").indices.items():
                            y = te["y3"].values[ix]
                            rows.append(dict(method=kind, seed=seed, trace=t, macro_f1=f1_score(y, pr[ix], average="macro"),
                                             cm=confusion_matrix(y, pr[ix], labels=[0, 1, 2])))
                log(f"taskb fold {f} done"); return rows
            cached(os.path.join(out, f"taskb_{f}.pkl"), go)
    if "shifts" in stages:
        def src(S, T, tag):
            g = np.array(sorted(S["trace"].unique())); np.random.default_rng(SPLIT_SEED).shuffle(g); cut = int(round(0.78 * len(g)))
            assert not set(g) & set(T["trace"])
            log(f"{tag}: train {cut} val {len(g) - cut} test {T['trace'].nunique()} traces")
            r = evaluate(S[S["trace"].isin(g[:cut])], S[S["trace"].isin(g[cut:])], {"main": T}, METHODS, {}, SEEDS, log, tag); log(tag + " done"); return r
        cached(os.path.join(out, "shift_speed.pkl"), lambda: src(M[M["speed"] < 70], M[M["speed"] == 70], "speed"))
        cached(os.path.join(out, "shift_density.pkl"), lambda: src(M[M["nodes"] < 150], M[M["nodes"] == 150], "density"))
        for r in (1, 2, 3):
            cached(os.path.join(out, f"shift_rsu_{r}.pkl"), lambda: src(M[(M["gws"] < 6) & (M["run"] != r)], M[(M["gws"] == 6) & (M["run"] == r)], f"rsu run {r}"))
    if "transfer" in stages or "plain" in stages:
        P = prep(wp); P = P[~P["mixed"]]; FP = folds_plain(P); pf = P["trace"].map(FP)
        log(f"ad hoc network: windows {len(P)}, simulations {P['sim'].nunique()}, groups {P['trace'].nunique()}")
    if "transfer" in stages:
        def tf(S, T, tag):
            g = np.array(sorted(S["trace"].unique())); np.random.default_rng(SPLIT_SEED).shuffle(g); cut = int(round(0.75 * len(g)))
            r = evaluate(S[S["trace"].isin(g[:cut])], S[S["trace"].isin(g[cut:])], {"main": T}, METHODS, {}, SEEDS, log, tag); log(tag + " done"); return r
        cached(os.path.join(out, "transfer_plain_to_veh.pkl"), lambda: tf(P, M, "plain->veh"))
        cached(os.path.join(out, "transfer_veh_to_plain.pkl"), lambda: tf(M, P, "veh->plain"))
    if "plain" in stages:
        for f in range(9):
            def go():
                r = evaluate(P[~pf.isin([f, (f + 1) % 9])], P[pf == (f + 1) % 9], {"main": P[pf == f]}, METHODS, {}, SEEDS, log, f"plain fold {f}")
                log(f"plain fold {f} done"); return r
            cached(os.path.join(out, f"plain_{f}.pkl"), go)
    log("STAGES DONE " + " ".join(stages))


if __name__ == "__main__":
    main()
