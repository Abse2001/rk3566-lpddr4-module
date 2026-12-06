"""Slide a failing via along one of its own traces to a legal spot; re-route the other layer from a point on its own
trace to the new spot (fine grid + exact vertex optimisation). Nothing of other nets changes.
Usage: python3 slide.py <copper> <pads> <out> x,y [x,y ...]   env WIDTHS (default: keep trace width, then 0.1)"""
import json, sys, math, os
sys.path.insert(0, __file__.rsplit("/",1)[0]); from route1 import route, obstacles, optimize, slack
from shapely.geometry import Point, LineString, box
cu=json.load(open(sys.argv[1])); P=json.load(open(sys.argv[2])); out=sys.argv[3]
fv=[dict(v,net="GND") for v in P["footprintVias"]]
def pg(p): return Point(p["x"],p["y"]).buffer(p["w"]/2,32) if p["shape"]=="circle" else box(p["x"]-p["w"]/2,p["y"]-p["h"]/2,p["x"]+p["w"]/2,p["y"]+p["h"]/2)
def plen(p): return sum(math.dist(a,b) for a,b in zip(p,p[1:]))
def walk(pts, step=0.01):
    """points along polyline with cumulative distance and segment index"""
    out=[]; acc=0
    for k,(a,b) in enumerate(zip(pts,pts[1:])):
        L=math.dist(a,b); n=max(1,int(L/step))
        for i in range(n): t=i/n; out.append(((a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t),acc+L*t,k))
        acc+=L
    out.append((pts[-1],acc,len(pts)-2)); return out
def via_slack(x,y,net,skip_t,skip_v,hole=.15,d=.25):
    c=Point(x,y); m=9
    for p in P["pads"]:
        if (p["net"] is None or p["net"]!=net) and abs(p["x"]-x)<1 and abs(p["y"]-y)<1: m=min(m,pg(p).distance(c)-hole/2-.2)
    for i,t in enumerate(cu["traces"]):
        if i in skip_t or t["net"]==net or len(t["pts"])<2: continue
        if min(abs(q["x"]-x) for q in t["pts"])>3: continue
        m=min(m,LineString([(q["x"],q["y"]) for q in t["pts"]]).distance(c)-t["w"]/2-hole/2-.2)
    for i,o in enumerate(cu["vias"]+fv):
        if i in skip_v: continue
        dd=math.hypot(o["x"]-x,o["y"]-y)
        if dd>1: continue
        m=min(m,dd-o["hole"]/2-hole/2-.2)
        if o["net"]!=net: m=min(m,dd-o["d"]/2-hole/2-.2, dd-o["hole"]/2-d/2-.2)
    return m
report=[]
for a in sys.argv[4:]:
    tx,ty=map(float,a.split(",")); vi=min(range(len(cu["vias"])),key=lambda i:math.hypot(cu["vias"][i]["x"]-tx,cu["vias"][i]["y"]-ty)); v=cu["vias"][vi]; net=v["net"]
    stubs=[]
    for ti,t in enumerate(cu["traces"]):
        if t["net"]!=net: continue
        e=[(t["pts"][0]["x"],t["pts"][0]["y"]),(t["pts"][-1]["x"],t["pts"][-1]["y"])]
        if math.dist(e[0],(v["x"],v["y"]))<1e-6: stubs.append((ti,[(q["x"],q["y"]) for q in t["pts"]]))
        elif math.dist(e[1],(v["x"],v["y"]))<1e-6: stubs.append((ti,[(q["x"],q["y"]) for q in t["pts"]][::-1]))
    assert len(stubs)==2, stubs
    best=None
    for keep,other in ((0,1),(1,0)):
        tk,pk=stubs[keep]; to,po=stubs[other]; Lk=cu["traces"][tk]["layer"]; Lo=cu["traces"][to]["layer"]; wo=cu["traces"][to]["w"]
        qs=[q for q in walk(pk) if 0.03<q[1]<min(2.5,plen(pk)-0.05)]
        legal=[q for q in qs if via_slack(q[0][0],q[0][1],net,{tk,to},{vi})>0.003]
        print(vi,net,"slide along",Lk,"legal spots",len(legal),flush=True)
        rs=[r for r in walk(po) if r[1]<=min(3.0,plen(po)-0.02)][::5]
        tried=0
        for q in sorted(legal,key=lambda q:q[1]):
            if tried>=int(os.environ.get("TRY",12)): break
            tried+=1
            newv=dict(v,x=q[0][0],y=q[0][1])
            for w in sorted({wo,0.1},reverse=True):
                for R in sorted(rs,key=lambda r:-r[1])[:1]+[r for r in rs if r[1]>0.2]:
                    pass
                # route from far kept point of the other trace (R) to new via; try a few R from far to near
                done=False
                for R in sorted(rs,key=lambda r:-r[1])[:6]:
                    rr=route(cu,P,net,Lo,w,R[0],q[0],{to,tk},{vi},[newv],pad=0.8,relax=0.006)
                    if not rr: continue
                    g,h=obstacles(cu,P,net,Lo,{to,tk},{vi},[newv]); rr,s=optimize(rr,w,g,h,iters=8000)
                    if s<=0: continue
                    cost=plen(rr)-R[1]+q[1]  # added length (approx)
                    cand=(cost,dict(vi=vi,tk=tk,to=to,q=q,R=R,rr=rr,w=w,s=s,Lo=Lo,Lk=Lk))
                    if best is None or cand[0]<best[0]: best=cand
                    done=True; break
                if done: break
            if best: break
        if best: break
    if not best: report.append(dict(via=v.get("_orig_via_index"),net=net,result="FAILED")); print(report[-1]); continue
    c=best[1]; q=c["q"]; R=c["R"]
    # kept trace: from far end to q (cut at q); other trace: far part beyond R + new route
    tk=cu["traces"][c["tk"]]; pk=stubs[0][1] if stubs[0][0]==c["tk"] else stubs[1][1]
    pts_k=[q[0]]+pk[q[2]+1:]           # pk runs via -> far
    to=cu["traces"][c["to"]]; po=stubs[0][1] if stubs[0][0]==c["to"] else stubs[1][1]
    pts_o=c["rr"][::-1][:-1]+[R[0]]+po[R[2]+1:]   # new via -> ... -> R -> far
    pts_o=c["rr"][::-1]+po[R[2]+1:]
    cu["traces"][c["tk"]]=dict(tk,pts=[{"x":x,"y":y} for x,y in pts_k])
    cu["traces"][c["to"]]=dict(to,pts=[{"x":x,"y":y} for x,y in pts_o],w=to["w"]) if c["w"]==to["w"] else dict(to,pts=[{"x":x,"y":y} for x,y in pts_o])
    if c["w"]!=to["w"]:
        # keep original width beyond R, new width on the new route
        cu["traces"][c["to"]]=dict(to,pts=[{"x":x,"y":y} for x,y in po[R[2]+1:][::-1][::-1]] and [{"x":x,"y":y} for x,y in [R[0]]+po[R[2]+1:]])
        cu["traces"].append(dict(to,w=c["w"],pts=[{"x":x,"y":y} for x,y in c["rr"][::-1]]))
    v["x"],v["y"]=q[0]
    report.append(dict(via=v.get("_orig_via_index"),net=net,moved=round(math.dist(q[0],(tx,ty)),3),slid_on=c["Lk"],rerouted=c["Lo"],w=c["w"],slack=round(c["s"],5),len_change=round(best[0],3)))
    print(report[-1],flush=True)
    json.dump(cu,open(out,"w"))
json.dump(cu,open(out,"w"))
