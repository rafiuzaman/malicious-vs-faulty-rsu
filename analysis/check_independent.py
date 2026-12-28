"""check_independent.py -- second program for the main detector, written apart from detect.py, and training with shuffled labels.
Usage: python check_independent.py <windows_vehicular.pkl> <outdir of detect.py> <tables dir> <outdir>"""
import json, os, pickle, sys, time, numpy as np, pandas as pd
from xgboost import XGBClassifier
from scipy.stats import rankdata
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from features import ALL
WIN,RUN,TAB,OUT=sys.argv[1:5]; os.makedirs(OUT,exist_ok=True)
V=pd.read_pickle(WIN)
V=V[(V.time>=70)&(~V.mixed)].sort_values(["sim","gw","time"],kind="stable").reset_index(drop=True)
V["tr"]=V.nodes.astype(str)+"_"+V.speed.astype(str)+"_"+V.run.astype(str)
ATT={"blackhole","selective","onoff","advflood","attract","mimic"}
# own Latin-square construction, checked against the saved fold file
F=json.load(open(RUN+"/folds_vehicular.json"))
chk=pd.DataFrame([(k,)+tuple(map(int,k.split("_")))+(f,) for k,f in F.items()],columns=["t","n","s","r","f"])
print("folds balanced:",all(g.n.nunique()==3 and g.s.nunique()==3 and g.r.nunique()==3 for _,g in chk.groupby("f")))
V["fold"]=V.tr.map(F)
def auc(y,s):
    r=rankdata(s); n1=y.sum(); n0=len(y)-n1
    return (r[y==1].sum()-n1*(n1+1)/2)/(n1*n0)
def ap(y,s):
    o=np.argsort(-s,kind="stable"); s=s[o]; y=y[o]; last=np.r_[s[1:]!=s[:-1],True]
    tp=np.cumsum(y)[last]; n=(np.arange(len(y))+1)[last]; return float((np.diff(np.r_[0,tp/y.sum()])*(tp/n)).sum())
KM=[(1,1),(2,2),(2,3),(3,3),(3,4),(3,5),(4,4),(4,5),(5,6),(6,6)]
def rsu(d,s,thr,k,m):
    # matrix version: one row per RSU, one column per window in time order (missing = no hit)
    if "_mx" not in d.attrs:
        gid=d.groupby(["sim","gw"],sort=False).ngroup().values; pos=d.groupby(["sim","gw"],sort=False).cumcount().values
        first=np.r_[True,gid[1:]!=gid[:-1]]; last=np.r_[gid[1:]!=gid[:-1],True]
        d.attrs["_mx"]=(gid,pos,gid.max()+1,pos.max()+1,d.loc[first,["sim","gw","tr"]].reset_index(drop=True),d.wcond.values[last])
    gid,pos,G,P,meta,cond=d.attrs["_mx"]
    H=np.zeros((G,P+m-1),int); H[gid,pos+m-1]=s>thr
    c=(np.lib.stride_tricks.sliding_window_view(H,m,axis=1).sum(-1)>=k).any(1)
    return meta.assign(cond=cond,c=c)
def bal(g):
    mal=g.cond.isin(ATT); return g.c[mal].mean(),g.c[~mal].mean()
def run(tr,va,te,ytr,p,seed):
    m=XGBClassifier(n_estimators=300,subsample=.8,colsample_bytree=.8,n_jobs=2,random_state=seed,tree_method="hist",eval_metric="logloss",**p).fit(tr[ALL].values,ytr)
    sv=m.predict_proba(va[ALL].values)[:,1]; st=m.predict_proba(te[ALL].values)[:,1]
    neg=np.sort(sv[va.y.values==0]); thr=neg[int(np.ceil(.99*(len(neg)-1)))]
    best=None
    for km in KM:
        r,f=bal(rsu(va,sv,thr,*km)); key=(f<=.05,(r,-f,-km[1]) if f<=.05 else (-f,r,0))
        if best is None or key>best[0]: best=(key,km)
    g=rsu(te,st,thr,*best[1]); rows=[]
    for t,ix in te.groupby("tr").indices.items():
        y=te.y.values[ix]; r,f=bal(g[g.tr==t]); rows.append((t,auc(y,st[ix]),ap(y,st[ix]),r,f,(r+1-f)/2))
    return pd.DataFrame(rows,columns=["trace","roc","pr","rec","fc","bal"])
t0=time.time(); R=[];S=[]
for f in range(9):
    te=V[V.fold==f].copy(); va=V[V.fold==(f+1)%9].copy(); tr=V[~V.fold.isin([f,(f+1)%9])]
    assert not (set(tr.tr)&set(te.tr)) and not (set(va.tr)&set(te.tr)) and not (set(tr.tr)&set(va.tr))
    p=pickle.load(open(RUN+f"/within_{f}.pkl","rb"))[1]["XGB (all)"]
    for seed in (42,43,44):
        R.append(run(tr,va,te,tr.y.values,p,seed).assign(seed=seed))
        rng=np.random.default_rng(1000*f+seed)
        S.append(run(tr,va,te,rng.permutation(tr.y.values),p,seed).assign(seed=seed,kind="windows shuffled"))
        key=(tr.sim+"|"+tr.gw.astype(str)).values; lab=tr.groupby(key,sort=False).y.first(); lab=pd.Series(rng.permutation(lab.values),index=lab.index)
        S.append(run(tr,va,te,lab.loc[key].values,p,seed).assign(seed=seed,kind="RSUs shuffled"))
    pd.concat(R).to_csv(OUT+"/independent_xgb_per_trace.csv",index=False); pd.concat(S).to_csv(OUT+"/shuffled_labels_per_trace.csv",index=False)
    print(f,round(time.time()-t0),flush=True)
R=pd.concat(R);S=pd.concat(S)
a=R.groupby("trace")[["roc","pr","rec","fc","bal"]].mean(); print("independent XGB (all):",a.mean().round(4).to_dict())
T=pd.read_csv(TAB+"/within_far1.csv").set_index("method").loc["XGB (all)"]
print("table:",T[["roc_auc","pr_auc","gw_recall","gw_fc_all","gw_bal_acc"]].round(4).to_dict())
Q=S.groupby(["kind","trace"])[["roc","pr","bal"]].mean().reset_index()
print(Q.groupby("kind")[["roc","pr","bal"]].agg(["mean","min","max"]).round(3).to_string())
