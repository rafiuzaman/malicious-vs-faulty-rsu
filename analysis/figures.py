"""figures.py -- Figures 1 to 6 of the paper from the result tables.
Usage: python figures.py <results dir> <trace v100_s30_r1.tcl> <outdir>"""
import os, re, sys, numpy as np, pandas as pd, matplotlib
matplotlib.use("Agg"); import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Ellipse, Rectangle, FancyArrowPatch
RES,TRACE,OUT=sys.argv[1:4]; os.makedirs(OUT,exist_ok=True); T=RES+"/detection/"
plt.rcParams.update({"font.size":9,"axes.titlesize":9,"axes.labelsize":9,"legend.fontsize":8.5,"xtick.labelsize":8,"ytick.labelsize":8,"axes.spines.top":False,"axes.spines.right":False,
    "axes.titlelocation":"left","legend.frameon":False,"savefig.dpi":400,"savefig.bbox":"tight","savefig.pad_inches":0.03})
def panel_letter(ax,l,dx=-.18,dy=1.02): ax.text(dx,dy,l,transform=ax.transAxes,fontsize=10,fontweight="bold",va="bottom",ha="left")
bud=pd.read_csv(T+"budget_main.csv"); u=pd.read_csv(T+"unseen.csv"); G=pd.read_csv(RES+"/delivery/net_gains_points.csv"); R=pd.read_csv(RES+"/delivery/net_runs.csv")
conds=["lossy10","lossy30","slow","overload","leave","flaky","blackhole","selective","onoff","advflood","attract","mimic"]; MAL=set(conds[6:])
Q=R[~R["mix"]].copy(); Q["kind"]=np.where(Q.cond=="healthy","healthy",np.where(Q.cond.isin(MAL),"attack","fault"))
rng=np.random.default_rng(2026)
def ci(x):
    x=np.asarray(x,float); x=x[~np.isnan(x)]; b=x[rng.integers(0,len(x),(2000,len(x)))].mean(1); return x.mean(),np.quantile(b,.025),np.quantile(b,.975)
def cond_tab(m,f="within_far1.csv"):
    r=pd.read_csv(T+f).set_index("method").loc[m]; return {c:(r[c],r.get(c+"_lo",np.nan),r.get(c+"_hi",np.nan)) for c in conds}
def box(ax,x,y,w,h,t,fc="#FFFFFF",ec="#3B4A5A",lw=1.0,fs=8,bold=False,col="black"):
    ax.add_patch(FancyBboxPatch((x+.35,y-.45),w,h,boxstyle="round,pad=0,rounding_size=1.2",fc="#D9DDE1",ec="none",zorder=1))
    ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle="round,pad=0,rounding_size=1.2",fc=fc,ec=ec,lw=lw,zorder=2))
    ax.text(x+w/2,y+h/2,t,ha="center",va="center",fontsize=fs,zorder=3,fontweight="bold" if bold else "normal",color=col,linespacing=1.15)
def cyl(ax,x,y,w,h,t,fc="#EAF1F7",ec="#3B4A5A"):
    e=h*.20
    ax.add_patch(Rectangle((x,y+e/2),w,h-e,fc=fc,ec="none",zorder=2)); ax.add_patch(Ellipse((x+w/2,y+e/2),w,e,fc=fc,ec=ec,lw=1,zorder=2))
    ax.add_patch(Rectangle((x+.12,y+e/2),w-.24,e*.7,fc=fc,ec="none",zorder=2.5))
    ax.plot([x,x],[y+e/2,y+h-e/2],color=ec,lw=1,zorder=3); ax.plot([x+w,x+w],[y+e/2,y+h-e/2],color=ec,lw=1,zorder=3)
    ax.add_patch(Ellipse((x+w/2,y+h-e/2),w,e,fc="#F7FAFC",ec=ec,lw=1,zorder=3)); ax.text(x+w/2,y+h/2-e*.25,t,ha="center",va="center",fontsize=8,zorder=4,linespacing=1.15)
def arr(ax,a,b,c="#3B4A5A",lw=1.2,cs="arc3,rad=0",ms=9):
    ax.add_patch(FancyArrowPatch(a,b,arrowstyle="-|>",mutation_scale=ms,lw=lw,color=c,connectionstyle=cs,zorder=1.5,shrinkA=0,shrinkB=0))

fig,ax=plt.subplots(figsize=(6.65,4.55)); ax.set_xlim(0,100); ax.set_ylim(0,66.4); ax.axis("off")
for y,t in((45.0,"1  Simulation"),(23.6,"2  Detection"),(2.6,"3  Exclusion")):
    ax.add_patch(Rectangle((0,y),100,19.6,fc="#F4F7FA",ec="none",zorder=0)); ax.text(1.0,y+17.2,t,fontsize=9,fontweight="bold",color="#22384F",va="center")
cyl(ax,1.5,47.8,17,12.6,"27 SUMO\nvehicle traces"); cyl(ax,21,47.8,19,12.6,"13 conditions of\none RSU: healthy,\n6 faults, 6 attacks")
box(ax,45,48.6,18,11,"ns-3 network,\n1,113 simulations,\n2, 4 or 6 RSUs")
box(ax,68.5,55.4,30,6.6,"Vehicles: traffic, adverts, load"); box(ax,68.5,47.4,30,6.6,"Wired side: delivery, heartbeats")
arr(ax,(40,54.1),(45,54.1)); ax.plot([10,10,54],[47.8,46.1,46.1],color="#3B4A5A",lw=1.2,zorder=1.5); arr(ax,(54,46.1),(54,48.6))
arr(ax,(63,55),(68.5,58.7)); arr(ax,(63,53.2),(68.5,50.7))
box(ax,75.5,25.8,23,12.4,"Feature table:\n38 features per RSU\nand 10-s window"); box(ax,50.5,25.8,20,12.4,"Nested 9-fold split\nby vehicle trace:\ntrain, validate, test")
box(ax,25.5,25.8,20,12.4,"Tuning, threshold\nand (k, m) set on\nvalidation traces"); box(ax,1.5,25.8,19,12.4,"RSU condemned if\nk of its last m\nwindows are flagged",fc="#E3EEF8",ec="#0072B2",lw=1.4)
arr(ax,(87,47.4),(87,38.2)); arr(ax,(75.5,32),(70.5,32)); arr(ax,(50.5,32),(45.5,32)); arr(ax,(25.5,32),(20.5,32))
box(ax,1.5,4.6,19,12.4,"Exclusion list:\nvehicles stop using\nthe condemned RSU"); box(ax,25.5,4.6,20,12.4,"Same simulation\nrepeated with\nthe exclusion")
box(ax,50.5,4.6,20,12.4,"References: no\nexclusion, perfect\nknowledge, rules"); box(ax,75.5,4.6,23,12.4,"Change in packet\ndelivery by attack,\nfault and RSU count",fc="#B34700",ec="#7A3000",col="white",bold=True)
arr(ax,(18,25.8),(18,17.0),c="#D55E00",lw=2.6,ms=13)
for a,b in(((20.5,10.8),(25.5,10.8)),((45.5,10.8),(50.5,10.8)),((70.5,10.8),(75.5,10.8))): arr(ax,a,b,c="#D55E00",lw=2.6,ms=13)
ax.add_patch(Ellipse((3.2,.9),3,.9,fc="#EAF1F7",ec="#3B4A5A",lw=.9)); ax.text(5.4,.9,"input data",fontsize=8,va="center")
ax.add_patch(FancyBboxPatch((19,.3),3,1.2,boxstyle="round,pad=0,rounding_size=.4",fc="white",ec="#3B4A5A",lw=.9)); ax.text(22.8,.9,"processing step",fontsize=8,va="center")
arr(ax,(42,.9),(46,.9)); ax.text(46.9,.9,"data flow",fontsize=8,va="center"); arr(ax,(60,.9),(64,.9),c="#D55E00",lw=2.6,ms=11); ax.text(64.9,.9,"path from decision to result",fontsize=8,va="center")
fig.subplots_adjust(0,0,1,1); fig.savefig(OUT+"/fig1_workflow.png"); plt.close(fig)

tr=open(TRACE).read(); pos={}
for l in tr.splitlines():
    m=re.match(r'\$node_\((\d+)\) set ([XY])_ (-?[\d.]+)',l)
    if m: pos.setdefault(int(m[1]),{})[m[2]]=float(m[3])
    m=re.match(r'\$ns_ at ([\d.]+) "\$node_\((\d+)\) setdest (-?[\d.]+) (-?[\d.]+)',l)
    if m and float(m[1])<=100: pos.setdefault(int(m[2]),{}).update(X=float(m[3]),Y=float(m[4]))
P=np.array([[p["X"],p["Y"]] for p in pos.values()])
fig,axs=plt.subplots(1,3,figsize=(6.75,2.75),sharey=True)
GP={2:[(375,750),(1125,750)],4:[(375,375),(1125,375),(375,1125),(1125,1125)],6:[(375,375),(750,375),(1125,375),(375,1125),(750,1125),(1125,1125)]}
for ax,(g,pp) in zip(axs,GP.items()):
    for k in range(5): ax.plot([0,1500],[k*375]*2,color="#C9CED3",lw=2.2,zorder=1); ax.plot([k*375]*2,[0,1500],color="#C9CED3",lw=2.2,zorder=1)
    for x,y in pp: ax.add_patch(plt.Circle((x,y),300,fc="#0072B2",alpha=.13,ec="#0072B2",lw=.8,zorder=1.5))
    h1=ax.scatter(P[:,0],P[:,1],s=9,c="#4D4D4D",zorder=3,label="vehicle"); h2=ax.scatter(*zip(*pp),marker="^",s=62,c="#D55E00",ec="black",lw=.6,zorder=4,label="roadside unit (RSU)")
    ax.set_xlim(-65,1565); ax.set_ylim(-65,1565); ax.set_aspect("equal"); ax.set_xticks([0,500,1000,1500]); ax.set_yticks([0,500,1000,1500]); ax.set_title(f"{g} RSUs"); ax.set_xlabel("x (m)")
axs[0].set_ylabel("y (m)")
h3=plt.Line2D([],[],marker="o",ls="",mfc="#CFE3F1",mec="#0072B2",ms=9,label="300-m radio range")
fig.subplots_adjust(left=.085,right=.99,top=.91,bottom=.27,wspace=.08); fig.legend(handles=[h1,h2,h3],loc="lower center",ncols=3,frameon=False)
fig.savefig(OUT+"/fig2_scenario.png"); plt.close(fig)

NAMES=dict(blackhole="Black hole",onoff="On-off",selective="Selective",attract="Attraction",advflood="Advert flood",mimic="Fault mimic",lossy10="Lossy link, 10%",lossy30="Lossy link, 30%",slow="Slow link",overload="Radio overload",leave="Power-off",flaky="Intermittent link")
AO=["blackhole","attract","advflood","onoff","selective","mimic"]; FO=["lossy30","lossy10","flaky","slow","overload","leave"]
STY={"DR rule":("#7F7F7F","s","Delivery rule"),"P14 trust":("#CC79A7","D","Trust score"),"LR (all)":("#009E73","^","Logistic regression"),"XGB (all)":("#0072B2","o","XGBoost")}
fig,axs=plt.subplots(1,2,figsize=(6.75,3.55),sharex=True)
bi=bud.set_index("method")
for ax,cs,tt in((axs[0],AO,"Attacks: detected"),(axs[1],FO,"Faults: wrongly condemned")):
    for i,cn in enumerate(cs):
        if i%2==0: ax.axhspan(i-.5,i+.5,color="#F3F5F7",zorder=0)
        for j,(m,(co,mk,lb)) in enumerate(STY.items()):
            v,l,h=bi.loc[m,cn],bi.loc[m,cn+"_lo"],bi.loc[m,cn+"_hi"]; y=i-.3+j*.2
            ax.plot([l,h],[y,y],color=co,lw=1.3,zorder=2); ax.scatter(v,y,s=26 if mk!="o" else 34,marker=mk,c=co,ec="black",lw=.4,zorder=3,label=lb if i==0 else None,clip_on=False)
    ax.set_yticks(range(len(cs)),[NAMES[c] for c in cs]); ax.set_ylim(len(cs)-.5,-.5); ax.set_xlim(-.03,1.03); ax.set_title(tt); ax.set_xticks([0,.25,.5,.75,1],["0","0.25","0.50","0.75","1"]); ax.set_xlabel("Share of RSUs condemned"); ax.grid(axis="x",color="#DADFE3",lw=.6); ax.set_axisbelow(True)
panel_letter(axs[0],"a"); panel_letter(axs[1],"b")
hs,ls=axs[0].get_legend_handles_labels(); fig.subplots_adjust(left=.135,right=.985,top=.91,bottom=.235,wspace=.47); fig.legend(hs,ls,loc="lower center",ncols=4,frameon=False)
fig.savefig(OUT+"/fig3_conditions.png"); plt.close(fig)
kn=cond_tab("XGB (all)"); un=u[u.method=="XGB (all)"].set_index("removed")
fig,axs=plt.subplots(1,2,figsize=(6.75,3.0),sharex=True)
for ax,cs,tt in((axs[0],AO,"Attacks: detected"),(axs[1],FO,"Faults: wrongly condemned")):
    for i,cn in enumerate(cs):
        v,l,h=kn[cn]; v2,l2,h2=un.loc[cn,["rate","lo","hi"]]
        ax.plot([v,v2],[i,i],color="#C3C9CF",lw=2.5,zorder=1,solid_capstyle="round")
        ax.plot([l,h],[i-.13]*2,color="#0072B2",lw=1.3,zorder=2); ax.plot([l2,h2],[i+.13]*2,color="#B34700",lw=1.3,zorder=2)
        ax.scatter(v,i-.13,s=34,c="#0072B2",ec="black",lw=.4,zorder=3,clip_on=False,label="condition seen in training" if i==0 else None); ax.scatter(v2,i+.13,s=36,marker="D",fc="white",ec="#B34700",lw=1.4,zorder=3,clip_on=False,label="condition left out of training" if i==0 else None)
    ax.set_yticks(range(len(cs)),[NAMES[c] for c in cs]); ax.set_ylim(len(cs)-.5,-.5); ax.set_xlim(-.03,1.03); ax.set_title(tt); ax.set_xticks([0,.25,.5,.75,1],["0","0.25","0.50","0.75","1"]); ax.set_xlabel("Share of RSUs condemned by XGBoost"); ax.grid(axis="x",color="#DADFE3",lw=.6); ax.set_axisbelow(True)
panel_letter(axs[0],"a"); panel_letter(axs[1],"b")
hs,ls=axs[0].get_legend_handles_labels(); fig.subplots_adjust(left=.135,right=.985,top=.9,bottom=.27,wspace=.47); fig.legend(hs,ls,loc="lower center",ncols=2,frameon=False)
fig.savefig(OUT+"/fig4_unseen.png"); plt.close(fig)


SA={"DR05":("#7F7F7F","s","Delivery rule"),"P145":("#CC79A7","D","Trust score"),"DRHB5":("#8C6D1F","v","Heartbeat rule"),"XGB":("#0072B2","o","XGBoost"),"ORACLE":("#000000","*","Perfect knowledge")}
gi=G.set_index(["set","arm"])
def forest(ax,sets,labs):
    for i,k in enumerate(sets):
        if i%2==0: ax.axhspan(i-.5,i+.5,color="#F3F5F7",zorder=0)
        for j,(a,(co,mk,lb)) in enumerate(SA.items()):
            r=gi.loc[(k,a)]; y=i-.34+j*.17
            ax.plot([r.lo,r.hi],[y,y],color=co,lw=1.3,zorder=2); ax.scatter(r.gain,y,s={"*":62,"o":32}.get(mk,24),marker=mk,c=co,ec="black",lw=.4,zorder=3,label=lb if i==0 else None)
    ax.axvline(0,color="black",lw=.9,zorder=1); ax.set_yticks(range(len(sets)),labs); ax.set_ylim(len(sets)-.5,-.5); ax.grid(axis="x",color="#DADFE3",lw=.6); ax.set_axisbelow(True); ax.set_xlabel("Change in packet delivery (points)")
fig,axs=plt.subplots(1,2,figsize=(6.75,3.55))
forest(axs[0],["healthy","fault","attack","mixed"],["Healthy","One fault","One attack","Fault and\nattack"]); axs[0].set_title("All RSU counts, by kind of run")
forest(axs[1],["attack rsu2","attack rsu4","attack rsu6"],["2 RSUs","4 RSUs","6 RSUs"]); axs[1].set_title("Runs with one attack, by RSU count")
axs[0].set_xlim(-5,5); axs[1].set_xlim(-10,6)
panel_letter(axs[0],"a"); panel_letter(axs[1],"b")
hs,ls=axs[0].get_legend_handles_labels(); fig.subplots_adjust(left=.105,right=.985,top=.91,bottom=.235,wspace=.28); fig.legend(hs,ls,loc="lower center",ncols=5,frameon=False,columnspacing=1.2,handletextpad=.3)
fig.savefig(OUT+"/fig5_delivery.png"); plt.close(fig)
gx=Q[Q.kind=="attack"].pivot_table(index=["cond","rsu","trace"],columns="arm",values="pdrA")
HO=((gx.ORACLE-gx.NONE)*100).unstack("rsu").groupby("cond").mean().loc[AO]; HX=((gx.XGB-gx.NONE)*100).unstack("rsu").groupby("cond").mean().loc[AO]
ng=Q[Q.kind=="attack"].assign(ng=lambda d:100*d.noGwA/d.genA).pivot_table(index=["rsu","trace"],columns="arm",values="ng")
fig=plt.figure(figsize=(6.75,3.15)); gs=fig.add_gridspec(1,3,left=.125,right=.99,top=.88,bottom=.17,width_ratios=[1,1,1.12],wspace=.12)
a1=fig.add_subplot(gs[0]); a2=fig.add_subplot(gs[1]); cax_h=None
for ax,H,t in((a1,HO,"Perfect knowledge"),(a2,HX,"XGBoost")):
    im=ax.imshow(H.values,cmap="RdBu",vmin=-15,vmax=15,aspect="auto")
    for i in range(6):
        for j in range(3):
            v=H.values[i,j]; ax.text(j,i,f"{v:+.1f}".replace("-","\u2212"),ha="center",va="center",fontsize=8.5,color="white" if abs(v)>9 else "black")
    ax.set_xticks(range(3),["2","4","6"]); ax.set_title(t); ax.set_xlabel("Number of RSUs"); ax.tick_params(length=0)
    for s in ax.spines.values(): s.set_visible(False)
a1.set_yticks(range(6),[NAMES[c] for c in AO]); a2.set_yticks([])
box3=a2.get_position(); 
a3=fig.add_axes([.765,.17,.225,.71])
for j,(a,co,mk,lb) in enumerate((("NONE","#7F7F7F","s","No exclusion"),("XGB","#0072B2","o","XGBoost"),("ORACLE","#000000","*","Perfect knowledge"))):
    for i,gg in enumerate((2,4,6)):
        m_,l_,h_=ci(ng.xs(gg,level="rsu")[a]); x=i+(j-1)*.2
        a3.plot([x,x],[l_,h_],color=co,lw=1.4); a3.scatter(x,m_,marker=mk,s=62 if mk=="*" else 30,c=co,ec="black",lw=.4,zorder=3,label=lb if i==0 else None)
a3.set_xticks(range(3),["2","4","6"]); a3.set_xlim(-.5,2.5); a3.set_ylim(0,44); a3.set_yticks([0,10,20,30,40]); a3.set_xlabel("Number of RSUs"); a3.set_ylabel("Packets with no usable RSU (%)"); a3.set_title("Loss of access"); a3.legend(loc="upper right",frameon=False,handletextpad=.2,borderaxespad=0.1)
a1.set_position([.125,.17,.235,.71]); a2.set_position([.40,.17,.235,.71])
for ax,l in((a1,"a"),(a2,"b"),(a3,"c")): panel_letter(ax,l,dx=-.12 if ax is not a3 else -.22)
fig.savefig(OUT+"/fig6_when_exclusion_helps.png"); plt.close(fig)
