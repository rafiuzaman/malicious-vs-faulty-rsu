"""delivery.py -- effect of the exclusion on packet delivery.
Usage: python delivery.py <replay_summaries.txt> <folder of the vehicular runs (.sum files)> <replay_plan.csv> <outdir>
Unit: the vehicle trace (nine traces of folds 0, 4 and 8). Outcome pdrA: delivery ratio of the packets sent after the attack or fault has started."""
import sys,re,glob,os,itertools
import numpy as np, pandas as pd
from scipy.stats import wilcoxon
src,GR,PL,out=sys.argv[1:5]; GR=GR.rstrip('/')+'/'; os.makedirs(out,exist_ok=True)
MAL={"blackhole","selective","onoff","advflood","attract","mimic"}
T={(50,30,1),(100,50,2),(150,70,3),(50,50,2),(100,70,3),(150,30,1),(50,70,3),(100,30,1),(150,50,2)}
KEYS=['pdrA','pdr','delayA','genA','deliveredA','noGwA','gwReach','relayed']
def kv(x): return dict(re.findall(r'(\w+)=(\S+)',x))
def row(k): return {q:float(k[q]) for q in KEYS}|{'excl':k['exclude']}
rp={}
if os.path.isfile(src):
    for l in open(src):
        a,s,x=l.rstrip('\n').split('|')[:3]; rp[a,s]=row(kv(x))
else:
    for f in glob.glob(src+'/*/*.sum'): rp[f.split('/')[-2],os.path.basename(f)[:-4]]=row(kv(open(f).readline()))
grid={}
for f in glob.glob(GR+'*.sum'):
    s=os.path.basename(f)[:-4]; m=re.match(r'(mix_)?v(\d+)_g(\d)_s(\d+)_([a-z0-9]+)(?:\+([a-z0-9]+))?_r(\d)$',s); mx,n,g,sp,c,c2,r=m.groups()
    if mx or (int(n),int(sp),int(r)) in T: grid[s]=dict(mix=bool(mx),veh=int(n),rsu=int(g),kmh=int(sp),cond=c,cond2=c2 or '-',run=int(r),trace=f'v{n}_s{sp}_r{r}',**row(kv(open(f).readline())))
plan=pd.read_csv(PL,dtype=str).fillna(''); P={(r.arm,r.sim):r for r in plan.itertuples()}
rows=[];miss={}
ARMS=['NONE','DR05','P145','DRHB5','XGB','XGBd10','XGBd30','XGB5','ORACLE']
for s,g in grid.items():
    for a in ARMS:
        ex='-'; d=g
        if a=='ORACLE':
            if g['cond'] in MAL or g['cond2'] in MAL: d=rp.get((a,s)); ex='oracle'
        elif (a,s) in P:
            p=P[a,s]; b=a; ex=p.exclude
            while (b,s) in P and P[b,s].same_as: b=P[b,s].same_as
            d=rp.get((b,s))
            if d is not None and d['excl']!=ex: raise SystemExit(f'exclusion differs {a} {s} {ex} {d["excl"]}')
        if d is None: miss[a]=miss.get(a,0)+1; continue
        rows.append({k:g[k] for k in('mix','veh','rsu','kmh','cond','cond2','run','trace')}|dict(sim=s,arm=a,exclude=ex)|{k:d[k] for k in KEYS})
R=pd.DataFrame(rows); R.to_csv(out+'/net_runs.csv',index=False)
nm=sum(not g['mix'] for g in grid.values()); print('simulations main',nm,'mixed',len(grid)-nm,'missing per arm',miss)
R['kind']=np.where(R.cond=='healthy','healthy',np.where(R.cond.isin(MAL),'attack','fault'))
ok=[a for a in ARMS if a not in miss]; M=R[~R['mix']]
rng=np.random.default_rng(2026)
def ci(x):
    x=np.asarray(x); b=x[rng.integers(0,len(x),(2000,len(x)))].mean(1); return x.mean(),np.quantile(b,.025),np.quantile(b,.975)
def tab(D,arms,lab):
    t=D.pivot_table(index='trace',columns='arm',values='pdrA',aggfunc='mean'); o=[]
    for a in arms: m,l,h=ci(t[a]); o.append(dict(set=lab,arm=a,traces=len(t),pdr=m,lo=l,hi=h))
    return t,o
O=[]; t,o=tab(M,ok,'all simulations (primary)'); O+=o; t.to_csv(out+'/net_trace_means.csv')
for k in('healthy','fault','attack'): O+=tab(M[M.kind==k],ok,k)[1]
for c in sorted(M.cond.unique()): O+=tab(M[M.cond==c],ok,'cond:'+c)[1]
for g in (2,4,6): O+=tab(M[M.rsu==g],ok,f'rsu:{g}')[1]
O+=tab(R[R['mix']],ok,'mixed runs')[1]
O=pd.DataFrame(O); O.to_csv(out+'/net_summary.csv',index=False)
pv=O.pivot(index='set',columns='arm',values='pdr')[ok]; print(pv.round(4).to_string())
def pair(t,ref,others,holm):
    o=[]
    for a in others:
        d=(t[ref]-t[a]).values; m,l,h=ci(d); p=wilcoxon(d).pvalue if np.any(d) else 1.0
        o.append(dict(ref=ref,other=a,diff=m,lo=l,hi=h,better=int((d>0).sum()),n=len(d),p=p))
    o=pd.DataFrame(o)
    if holm and len(o):
        i=np.argsort(o.p.values); q=np.maximum.accumulate(np.minimum(1,o.p.values[i]*(len(o)-np.arange(len(o))))); h=np.empty(len(o)); h[i]=q; o['p_holm']=h
    return o
if 'XGB' in ok:
    pr=pair(t,'XGB',[a for a in('DR05','DRHB5','P145') if a in ok],True); print('\nPRIMARY\n',pr.round(4).to_string()); pr.to_csv(out+'/net_primary.csv',index=False)
    ds=pair(t,'XGB',[a for a in ok if a not in('XGB','DR05','DRHB5','P145')],False); print('\nDESCRIPTIVE\n',ds.round(4).to_string()); ds.to_csv(out+'/net_descriptive.csv',index=False)
for k in('attack','fault','healthy'):
    q=M[M.kind==k].pivot_table(index='trace',columns='arm',values='pdrA'); x=pair(q,'NONE',[a for a in ok if a!='NONE'],False); x['diff']*=-1; x['lo'],x['hi']=-x.hi,-x.lo; x['better']=x.n-x.better
    print(f'\nGain over no exclusion, {k} (descriptive; better = traces with diff>=0)\n',x[['other','diff','lo','hi','better','n']].round(4).to_string()); x.to_csv(out+f'/net_gain_{k}.csv',index=False)

# Gains over no exclusion in points, for each kind of run and number of RSUs (Figs. 5 and 6)
rng=np.random.default_rng(2026); R['kind']=np.where(R['mix'],'mixed',R.kind)
def gains(d,lab):
    t=d.pivot_table(index='trace',columns='arm',values='pdrA'); o=[]
    for a in ('DR05','P145','DRHB5','XGB','ORACLE','XGBd10','XGBd30','XGB5'):
        x=(t[a]-t['NONE'])*100; m,l,h=ci(x); o.append(dict(set=lab,arm=a,n=len(x),gain=m,lo=l,hi=h,pos=int((x>0).sum())))
    return o
Q=R[R.kind!='mixed']; at=Q[Q.kind=='attack']; na=at[at.cond!='advflood']; G=[]
for k in ('healthy','fault','attack','mixed'): G+=gains(R[R.kind==k],k)
for g in (2,4,6): G+=gains(Q[Q.rsu==g],f'rsu{g}')+gains(at[at.rsu==g],f'attack rsu{g}')+gains(Q[(Q.kind=='fault')&(Q.rsu==g)],f'fault rsu{g}')
G+=gains(Q[Q.cond=='blackhole'],'blackhole')+gains(na,'attack w/o advflood')
for g in (2,4,6): G+=gains(na[na.rsu==g],f'attack w/o advflood rsu{g}')
pd.DataFrame(G).to_csv(out+'/net_gains_points.csv',index=False)
