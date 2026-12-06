import json, sys, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Rectangle
cu=json.load(open(sys.argv[1])); P=json.load(open(sys.argv[2])); out=sys.argv[3]; x0,x1,y0,y1=map(float,sys.argv[4].split(",")); hl=set(sys.argv[5].split(","))
C={"top":"#d62728","inner1":"#9467bd","inner2":"#bcbd22","inner3":"#1f77b4","inner4":"#8c564b","bottom":"#2ca02c"}
fig,ax=plt.subplots(figsize=(11,11*(y1-y0)/(x1-x0)))
for p in P["pads"]:
    if x0-1<p["x"]<x1+1 and y0-1<p["y"]<y1+1:
        fc="#ffd0d0" if p["layer"]=="top" else "#d0f0d0"; ec="k" if p["net"] in hl else "none"
        if p["shape"]=="circle": ax.add_patch(Circle((p["x"],p["y"]),p["w"]/2,fc=fc,ec=ec,lw=1.5))
        else: ax.add_patch(Rectangle((p["x"]-p["w"]/2,p["y"]-p["h"]/2),p["w"],p["h"],fc=fc,ec=ec,alpha=.8,lw=1.5))
        ax.text(p["x"],p["y"],str(p["net"])[:10],fontsize=5,ha="center")
for t in cu["traces"]:
    xs=[q["x"] for q in t["pts"]]; ys=[q["y"] for q in t["pts"]]
    if max(xs)<x0-1 or min(xs)>x1+1 or max(ys)<y0-1 or min(ys)>y1+1: continue
    a=0.95 if t["net"] in hl else 0.18
    ax.plot(xs,ys,color=C[t["layer"]],lw=t["w"]*72*11/(x1-x0),alpha=a,solid_capstyle="round")
for i,v in enumerate(cu["vias"]+[dict(w,net="GND") for w in P["footprintVias"]]):
    if x0<v["x"]<x1 and y0<v["y"]<y1:
        ax.add_patch(Circle((v["x"],v["y"]),v["d"]/2,fc="none",ec="orange" if v["net"] in hl else "#555",lw=2))
        if v["net"] in hl: ax.text(v["x"],v["y"]+.15,str(i),fontsize=7,color="orange")
ax.set_xlim(x0,x1); ax.set_ylim(y0,y1); ax.set_aspect("equal"); ax.set_title(f"highlighted: {sys.argv[5]}  (red top, purple in1, olive in2, blue in3, brown in4, green bottom)")
plt.savefig(out,dpi=110,bbox_inches="tight")
