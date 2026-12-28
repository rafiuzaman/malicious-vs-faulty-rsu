"""features.py -- build the table of features, one row per RSU (gateway, "gw") and 10-s window.

Usage: python features.py <folder with the .csv and .sum files> <windows.pkl>

Input : *.csv (one row per RSU per 10-s window, written by iim_gw.cc) and *.sum (summary line of the run).
Output: windows.pkl with ids, labels and features.  Ground truth (cond, group) is never a feature.

Feature groups (the ablation drops one group at a time):
  MANET  : what the MANET side sees (traffic offered to the gateway, its radio neighbourhood)
  ADVERT : advert observations at MANET nodes (part of the MANET side)
  WIRED  : what router R / host H see (delivery, delay, heartbeat echoes, per-source delivery spread)
  BURST  : variation over the last 3 windows of the same gateway (the simulator logs 10-s windows only,
           so burstiness is measured across windows, not as loss autocorrelation over 1-s bins)
  PEER   : value minus the median of the other gateways in the same window
"""
import glob, os, re, sys
import numpy as np, pandas as pd

LAM = 0.9 ** 10          # memory of the trust score: 0.9 per second, expressed per 10-s window
BETA, SMIN = 0.5, 10.0   # evidence that the trust score requires: fraction and floor

MANET = ["data_to", "n_src", "nb_count", "nb_tx", "nb_rx", "nb_load"]
ADVERT = ["adv_rx", "adv_heard_nodes", "adv_heard_frac", "adv_first", "adv_max_hops", "sol_reply_rx"]
WIRED = ["data_at_h", "delay_h", "hb_back", "hb_ratio", "hb_rtt", "dr", "no_traffic", "n_src3", "src_dr_sd"]
BURST = ["dr_std3", "dr_min3", "dr_d1", "hb_ratio_std3", "data_to_cv3"]
PEER_BASE = ["data_to", "n_src", "nb_tx", "adv_rx", "adv_heard_frac", "adv_first", "adv_max_hops",
             "dr", "hb_ratio", "delay_h", "hb_rtt", "src_dr_sd"]
PEER = ["p_" + c for c in PEER_BASE]
PEER_MANET = ["p_data_to", "p_n_src", "p_nb_tx", "p_adv_rx", "p_adv_heard_frac", "p_adv_first", "p_adv_max_hops"]
PEER_ADVERT = ["p_adv_rx", "p_adv_heard_frac", "p_adv_first", "p_adv_max_hops"]
WIRED_BASED = set(WIRED) | set(BURST) | {"p_dr", "p_hb_ratio", "p_delay_h", "p_hb_rtt", "p_src_dr_sd"}
ALL = MANET + ADVERT + WIRED + BURST + PEER
MANET_ONLY = MANET + ADVERT + PEER_MANET

NAME = re.compile(r"^(mix_)?(?:n|v)(\d+)_(?:gw|g)(\d+)_(?:v|s)(\d+)_([a-z0-9]+)(?:\+([a-z0-9]+))?_r(\d+)$")


def read_sum(path):
    s = open(path).read()
    kv = dict(re.findall(r"(\w+)=([^\s]+)", s))
    return {"nodes_sim": int(kv.get("nodes", 0)), "suspect": int(kv["suspect"]), "suspect2": int(kv["suspect2"]), "pdr": float(kv["pdr"]),
            "gwReach": float(kv["gwReach"]), "wall_s": float(kv.get("wall_s", "nan"))}


def load(grid):
    rows, sims = [], []
    for f in sorted(glob.glob(os.path.join(grid, "*.csv"))):
        tag = os.path.basename(f)[:-4]
        m = NAME.match(tag)
        if not m:
            raise ValueError("unexpected file name " + tag)
        mix, n, g, v, c, c2, r = m.groups()
        sm = read_sum(f[:-4] + ".sum")
        sims.append(dict(sim=tag, mixed=bool(mix), nodes=int(n), gws=int(g), speed=int(v), cond=c, cond2=c2 or "-",
                         run=int(r), **sm))
        d = pd.read_csv(f)
        d = d.drop(columns=["run"])  # the run number comes from the file name (same value)
        d.insert(0, "sim", tag)
        rows.append(d)
    w = pd.concat(rows, ignore_index=True)
    s = pd.DataFrame(sims)
    w = w.merge(s[["sim", "mixed", "nodes", "nodes_sim", "gws", "speed", "run", "suspect", "suspect2"]], on="sim")
    w = w.rename(columns={"cond": "wcond", "group": "wgroup"})
    return w, s


def p14_trust(d):
    """Trust score with memory: decayed counts of packets sent to the RSU (data_to) and arrived at the host (data_at_h)."""
    S = A = rh = 0.0
    out = []
    for s_n, a_n in zip(d["data_to"].values, d["data_at_h"].values):
        S = LAM * S + s_n
        A = LAM * A + min(a_n, s_n)
        rh = LAM * rh + (1 - LAM) * s_n
        sreq = max(SMIN, BETA * rh / (1 - LAM))
        out.append(A / S if (S >= sreq and S > 0) else 1.0)
    return np.array(out)


def build(w):
    w = w.sort_values(["sim", "gw", "time"]).reset_index(drop=True)
    w["nb_load"] = (w["nb_tx"] + w["nb_rx"]) / w["nb_count"].clip(lower=1)
    w["adv_heard_frac"] = w["adv_heard_nodes"] / w["nodes_sim"]  # nodes in the simulation (parked and moving vehicles)
    w["hb_ratio"] = np.where(w["hb_sent"] > 0, w["hb_back"] / w["hb_sent"].clip(lower=1), 1.0)
    w["no_traffic"] = (w["data_to"] == 0).astype(int)
    # delivery ratio at H; a window with no offered traffic is "unmeasured" and presumed fine
    w["dr"] = np.where(w["data_to"] > 0, (w["data_at_h"] / w["data_to"].clip(lower=1)).clip(upper=1.5), 1.0)
    grp = w.groupby(["sim", "gw"], sort=False)
    w["dr_std3"] = grp["dr"].transform(lambda x: x.rolling(3, min_periods=1).std().fillna(0))
    w["dr_min3"] = grp["dr"].transform(lambda x: x.rolling(3, min_periods=1).min())
    w["dr_d1"] = grp["dr"].transform(lambda x: x.diff().fillna(0))
    w["hb_ratio_std3"] = grp["hb_ratio"].transform(lambda x: x.rolling(3, min_periods=1).std().fillna(0))
    w["data_to_cv3"] = grp["data_to"].transform(
        lambda x: (x.rolling(3, min_periods=1).std().fillna(0) / x.rolling(3, min_periods=1).mean().clip(lower=1)))
    # peer-relative values: gateway value minus the median of the OTHER gateways in the same window
    for c in PEER_BASE:
        vals = w.groupby(["sim", "time"])[c].transform(lambda x: _others_median(x.values))
        w["p_" + c] = (w[c] - vals).fillna(0.0)
    # baselines
    w["trust_p14"] = grp.apply(lambda d: pd.Series(p14_trust(d), index=d.index)).reset_index(level=[0, 1], drop=True)
    w["y"] = (w["wgroup"] == "malicious").astype(int)
    w["y3"] = w["wgroup"].map({"healthy": 0, "faulty": 1, "malicious": 2})
    # DR-HB rule: loss of data that the heartbeat loss does not explain
    w["dr_hb"] = (w["hb_ratio"].clip(upper=1) - w["dr"].clip(upper=1)).clip(lower=0)
    # gateway role in the run (for gateway-level reporting)
    w["role"] = np.where(w["gw"] == w["suspect"], "suspect", np.where(w["gw"] == w["suspect2"], "suspect2", "peer"))
    return w


def _others_median(a):
    n = len(a)
    if n < 2:
        return np.full(n, np.nan)
    out = np.empty(n)
    for i in range(n):
        out[i] = np.median(np.delete(a, i))
    return out


if __name__ == "__main__":
    grid, out = sys.argv[1], sys.argv[2]
    w, s = load(grid)
    w = build(w)
    w.to_pickle(out)
    s.to_csv(os.path.splitext(out)[0] + "_sims.csv", index=False)
    print("sims", len(s), "mixed", int(s["mixed"].sum()), "windows", len(w), "features", len(ALL))
