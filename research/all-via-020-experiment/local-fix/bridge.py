"""Bridge: drop listed vias/traces of one net and connect a point on a kept trace (or a kept via) to a kept via with
one new trace on a chosen layer (fine route + exact optimisation). Prints candidates; writes the best.
Usage: python3 bridge.py <copper> <pads> <out> NET drop_vias drop_traces src_spec target_via_xy layers widths
  src_spec: 'v:x,y' (via) or 't:x,y' (the trace with a vertex at x,y; sample along it), layers/widths comma lists."""
import json, sys, math
sys.path.insert(0, __file__.rsplit("/",1)[0]); from route1 import route, obstacles, optimize
cu=json.load(open(sys.argv[1])); P=json.load(open(sys.argv[2])); out=sys.argv[3]; NET=sys.argv[4]
def near_v(xy): return min((j for j,o in enumerate(cu["vias"]) if o["net"]==NET), key=lambda j: math.dist((cu["vias"][j]["x"],cu["vias"][j]["y"]),xy))
def xy(s): return tuple(map(float,s.split(",")))
DV={near_v(xy(s)) for s in sys.argv[5].split(";") if s}
DT=set()
for s in sys.argv[6].split(";"):
    if not s: continue
    p=xy(s); DT|={i for i,t in enumerate(cu["traces"]) if t["net"]==NET and any(math.dist((q["x"],q["y"]),p)<0.01 for q in t["pts"])}
print("drop vias",DV,"drop traces",DT, [ (cu["traces"][i]["layer"],cu["traces"][i]["w"]) for i in DT])
kind,s=sys.argv[7].split(":"); src=xy(s)
tv=near_v(xy(sys.argv[8])); T=(cu["vias"][tv]["x"],cu["vias"][tv]["y"])
if kind=="v":
    j=near_v(src); S=[((cu["vias"][j]["x"],cu["vias"][j]["y"]),None,0)]
else:
    ti=[i for i,t in enumerate(cu["traces"]) if t["net"]==NET and i not in DT and any(math.dist((q["x"],q["y"]),src)<0.01 for q in t["pts"])][0]
    pts=[(q["x"],q["y"]) for q in cu["traces"][ti]["pts"]]
    if math.dist(pts[0],src)>math.dist(pts[-1],src): pts=pts[::-1]   # walk from src end
    S=[]; acc=0
    for k,(a,b) in enumerate(zip(pts,pts[1:])):
        L=math.dist(a,b); n=max(1,int(L/0.05))
        for i in range(n): t=i/n; S.append(((a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t),(ti,k,pts),acc+L*t))
        acc+=L
from shapely.geometry import Point, LineString, box
fvs=[dict(v,net="GND") for v in P["footprintVias"]]
def pg(p): return Point(p["x"],p["y"]).buffer(p["w"]/2,32) if p["shape"]=="circle" else box(p["x"]-p["w"]/2,p["y"]-p["h"]/2,p["x"]+p["w"]/2,p["y"]+p["h"]/2)
def via_slack(c0):
    x,y=c0; c=Point(x,y); m=9
    for p in P["pads"]:
        if (p["net"] is None or p["net"]!=NET) and abs(p["x"]-x)<1 and abs(p["y"]-y)<1: m=min(m,pg(p).distance(c)-.275)
    for i,t in enumerate(cu["traces"]):
        if i in DT or t["net"]==NET or len(t["pts"])<2 or min(abs(q["x"]-x) for q in t["pts"])>3: continue
        m=min(m,LineString([(q["x"],q["y"]) for q in t["pts"]]).distance(c)-t["w"]/2-.275)
    for i,o in enumerate(cu["vias"]+fvs):
        if i in DV: continue
        dd=math.hypot(o["x"]-x,o["y"]-y)
        if dd<1: m=min(m,dd-o["hole"]/2-.275, (dd-o["d"]/2-.275) if o["net"]!=NET else 9)
    return m
import os, re as _re
from shapely.geometry import Polygon
EG=[]
FAST=_re.compile(r"^(HDMI_TX_[CD]|MIPI_|PCIE20_|USB_OTG0_D|EMMC_|CM4_SD_|DDR_)")
for t in cu["traces"]:
    if t["layer"] in ("top","bottom") and FAST.match(t["net"]) and len(t["pts"])>1:
        EG.append(("__ref__", "inner1" if t["layer"]=="top" else "inner4", LineString([(q["x"],q["y"]) for q in t["pts"]]).buffer(t["w"]/2+3*0.0764-0.1+0.002)))
SOFTG=[]
if os.environ.get("SOFT3"):
    for t in cu["traces"]:
        if t["layer"]=="inner3" and FAST.match(t["net"]) and len(t["pts"])>1:
            SOFTG.append(("inner4",LineString([(q["x"],q["y"]) for q in t["pts"]]).buffer(t["w"]/2+float(os.environ.get("SOFTW","0.25")))))
if os.environ.get("REF3"):
    for t in cu["traces"]:
        if t["layer"]=="inner3" and FAST.match(t["net"]) and len(t["pts"])>1:
            EG.append(("__ref3__","inner4",LineString([(q["x"],q["y"]) for q in t["pts"]]).buffer(float(os.environ.get("REF3")))))
for pl in json.load(open(os.environ.get("PLANES","spec-hardening/github-handoff-final/planes.json"))):
    if pl["net"] in os.environ.get("AVOID_PLANES","").split(","):
        EG.append(("__plane__",pl["layer"],Polygon([(q["x"],q["y"]) for q in pl["outer"]],[[(q["x"],q["y"]) for q in h] for h in pl.get("holes",[])]).buffer(-0.1+0.002)))
best=None
for w in map(float,sys.argv[10].split(",")):
    for L in sys.argv[9].split(","):
        for (p,info,d) in [s for s in S if s[2]<=float(__import__("os").environ.get("MAXD",2))][::int(__import__("os").environ.get("STEP",1))]:
            needv = info is not None and cu["traces"][info[0]]["layer"]!=L
            if needv and via_slack(p)<=0.002: continue
            r=route(cu,P,NET,L,w,p,T,DT,DV,[],pad=1.0,relax=float(os.environ.get("RL","0.006")),extra_geoms=EG,soft=SOFTG,pen=float(os.environ.get("SOFT3","0") or 0))
            if not r: continue
            g,h=obstacles(cu,P,NET,L,DT,DV,[],extra_geoms=EG); r,sl=optimize(r,w,g,h,iters=int(os.environ.get("ITERS",10000)))
            for _ in range(int(os.environ.get("REFINE",0))):
                if sl>0: break
                rr=[r[0]]
                for a_,b_ in zip(r,r[1:]):
                    if math.dist(a_,b_)>0.15: rr.append(((a_[0]+b_[0])/2,(a_[1]+b_[1])/2))
                    rr.append(b_)
                r,sl=optimize(rr,w,g,h,iters=int(os.environ.get("ITERS",10000)))
            ln=sum(math.dist(a,b) for a,b in zip(r,r[1:])); print(w,L,"from",tuple(round(c,3) for c in p),"len",round(ln,3),"slack",round(sl,5),flush=True)
            if sl>0: best=(w,L,p,info,r,sl,needv); break
        if best: break
    if best: break
if not best: sys.exit("FAILED")
w,L,p,info,r,sl,needv=best
if info:
    ti,k,pts=info; t=cu["traces"][ti]
    # cut the source trace at p: keep the part away from src
    newpts=[p]+pts[k+1:]
    cu["traces"][ti]=dict(t,pts=[{"x":x,"y":y} for x,y in newpts])
base=dict(cu["traces"][next(iter(DT))]) if DT else dict(cu["traces"][0],net=NET)
cu["traces"]=[t for i,t in enumerate(cu["traces"]) if i not in DT]+[dict(base,net=NET,layer=L,w=w,pts=[{"x":x,"y":y} for x,y in r])]
nv=[dict(cu["vias"][next(iter(DV))] if DV else cu["vias"][tv],x=p[0],y=p[1],net=NET)] if needv else []
cu["vias"]=[o for i,o in enumerate(cu["vias"]) if i not in DV]+nv
print("new via" if needv else "no new via")
json.dump(cu,open(out,"w")); print("WROTE",L,w,"slack",sl)
