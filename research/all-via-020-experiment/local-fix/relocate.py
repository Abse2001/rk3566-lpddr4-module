"""Relocate one via to a legal site (anywhere within RADIUS) and re-route both of its stubs from points on their own
paths (fine route + exact optimisation). Optional RIP=net1,net2: those nets' traces inside the window are ignored for
the site and stub search, then re-routed piecewise (each ripped piece between its two kept points, same layer/width).
Usage: python3 relocate.py <copper> <pads> <out> x,y   env RADIUS, PRE='idx:x,y;...' (pre-move other vias), RIP"""
import json, sys, math, os
sys.path.insert(0, __file__.rsplit("/",1)[0]); from route1 import route, obstacles, optimize, slack
from shapely.geometry import Point, LineString, box
cu=json.load(open(sys.argv[1])); P=json.load(open(sys.argv[2])); out=sys.argv[3]
fvs=[dict(v,net="GND") for v in P["footprintVias"]]
def pg(p): return Point(p["x"],p["y"]).buffer(p["w"]/2,32) if p["shape"]=="circle" else box(p["x"]-p["w"]/2,p["y"]-p["h"]/2,p["x"]+p["w"]/2,p["y"]+p["h"]/2)
def plen(p): return sum(math.dist(a,b) for a,b in zip(p,p[1:]))
def movevia(i,x,y):
    v=cu["vias"][i]
    for t in cu["traces"]:
        if t["net"]!=v["net"]: continue
        for k in (0,len(t["pts"])-1):
            if abs(t["pts"][k]["x"]-v["x"])<1e-6 and abs(t["pts"][k]["y"]-v["y"])<1e-6: t["pts"][k]={"x":x,"y":y}
    v["x"],v["y"]=x,y
for s in filter(None,os.environ.get("PRE","").split(";")):
    a,b=s.split(":"); ox,oy=map(float,a.split(",")); i=min(range(len(cu["vias"])),key=lambda j:math.hypot(cu["vias"][j]["x"]-ox,cu["vias"][j]["y"]-oy)); assert math.hypot(cu["vias"][i]["x"]-ox,cu["vias"][i]["y"]-oy)<1e-3; movevia(i,*map(float,b.split(",")))
tx,ty=map(float,sys.argv[4].split(",")); vi=min(range(len(cu["vias"])),key=lambda i:math.hypot(cu["vias"][i]["x"]-tx,cu["vias"][i]["y"]-ty)); v=cu["vias"][vi]; net=v["net"]
RAD=float(os.environ.get("RADIUS",0.8)); RIP=set(filter(None,os.environ.get("RIP","").split(",")))
win=box(tx-RAD-0.4,ty-RAD-0.4,tx+RAD+0.4,ty+RAD+0.4)
stubs=[]
for ti,t in enumerate(cu["traces"]):
    if t["net"]!=net: continue
    p=[(q["x"],q["y"]) for q in t["pts"]]
    if math.dist(p[0],(v["x"],v["y"]))<1e-6: stubs.append((ti,p))
    elif math.dist(p[-1],(v["x"],v["y"]))<1e-6: stubs.append((ti,p[::-1]))
assert len(stubs)==2,stubs
ripped=[ti for ti,t in enumerate(cu["traces"]) if t["net"] in RIP and len(t["pts"])>1 and LineString([(q["x"],q["y"]) for q in t["pts"]]).intersects(win)]
skipT={s[0] for s in stubs}|set(ripped)
def via_slack(x,y):
    c=Point(x,y); m=9
    for p in P["pads"]:
        if (p["net"] is None or p["net"]!=net) and abs(p["x"]-x)<1 and abs(p["y"]-y)<1: m=min(m,pg(p).distance(c)-.275)
    for i,t in enumerate(cu["traces"]):
        if i in skipT or t["net"]==net or len(t["pts"])<2 or min(abs(q["x"]-x) for q in t["pts"])>3: continue
        m=min(m,LineString([(q["x"],q["y"]) for q in t["pts"]]).distance(c)-t["w"]/2-.275)
    for i,o in enumerate(cu["vias"]+fvs):
        if i==vi: continue
        dd=math.hypot(o["x"]-x,o["y"]-y)
        if dd<1: m=min(m,dd-o["hole"]/2-.275,(dd-o["d"]/2-.275) if o["net"]!=net else 9)
    return m
sites=[]; n=int(RAD/0.01)
for i in range(-n,n+1):
    for j in range(-n,n+1):
        x,y=tx+i*.01,ty+j*.01
        if math.hypot(x-tx,y-ty)>RAD: continue
        s=via_slack(x,y)
        if s>0.003: sites.append((math.hypot(x-tx,y-ty),x,y,s))
sites.sort(); print("legal sites",len(sites),sites[:3],flush=True)
def walk(pts, step=0.05):
    o=[]; acc=0
    for k,(a,b) in enumerate(zip(pts,pts[1:])):
        L=math.dist(a,b); m=max(1,int(L/step))
        for i in range(m): t=i/m; o.append(((a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t),acc+L*t,k))
        acc+=L
    o.append((pts[-1],acc,len(pts)-2)); return o
EG=[]
done=None
for (d,sx,sy,s) in sites[:int(os.environ.get("NSITES",15))]:
    newv=dict(v,x=sx,y=sy); res=[]
    for ti,pts in stubs:
        t=cu["traces"][ti]; got=None
        for R in [r for r in walk(pts) if 0.0<=r[1]<=min(2.0,plen(pts)-0.02)][::2][::-1] if False else [r for r in walk(pts) if r[1]<=min(2.0,plen(pts)-0.02)][::2]:
            rr=route(cu,P,net,t["layer"],t["w"],R[0],(sx,sy),skipT,{vi},[newv],pad=0.8,relax=0.006,extra_geoms=EG)
            if not rr: continue
            g,h=obstacles(cu,P,net,t["layer"],skipT,{vi},[newv],extra_geoms=EG); rr,sl=optimize(rr,t["w"],g,h,iters=6000)
            if sl>0: got=(ti,R,rr,sl); break
        if not got: break
        res.append(got)
        # later stubs must see this one
        EG=EG+[(net,t["layer"],LineString(got[2]).buffer(t["w"]/2))]
    EG=[]
    if len(res)==2: done=(sx,sy,res); break
    print("site",round(sx,3),round(sy,3),"stub fail",flush=True)
if not done: sys.exit("FAILED")
sx,sy,res=done
for (ti,R,rr,sl) in res:
    pts=dict(stubs)[ti]; keep=pts[R[2]+1:][::-1]+[R[0]] if False else None
    far=pts[R[2]+1:]   # pts run via -> far
    newpts=rr[::-1]+far  # new via -> R -> far
    t=cu["traces"][ti]; orig_first=(t["pts"][0]["x"],t["pts"][0]["y"])
    if math.dist(orig_first,(v["x"],v["y"]))>1e-6: newpts=newpts[::-1]
    cu["traces"][ti]=dict(t,pts=[{"x":x,"y":y} for x,y in newpts])
v["x"],v["y"]=sx,sy
print("RELOCATED",vi,net,"to",(round(sx,4),round(sy,4)),"moved",round(math.dist((sx,sy),(tx,ty)),3),"slacks",[round(r[3],5) for r in res])
if ripped:
    print("ripped (re-route pending):",[(cu["traces"][i]["net"],cu["traces"][i]["layer"]) for i in ripped])
json.dump(cu,open(out,"w"))
