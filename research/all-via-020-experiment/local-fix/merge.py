"""Remove a failing via whose stub ends on another via of the same net (which reaches every layer): the other layer's
trace is re-routed from that via to a point R on its own path, the failing via and the first stub are deleted.
Usage: python3 merge.py <copper> <pads> <out> x,y [...]   env WIDTHS=0.3,0.2,0.1 (capped at the original width)"""
import json, sys, math, os
sys.path.insert(0, __file__.rsplit("/",1)[0]); from route1 import route, obstacles, optimize
cu=json.load(open(sys.argv[1])); P=json.load(open(sys.argv[2])); out=sys.argv[3]
def plen(p): return sum(math.dist(a,b) for a,b in zip(p,p[1:]))
def walk(pts, step=0.02):
    o=[]; acc=0
    for k,(a,b) in enumerate(zip(pts,pts[1:])):
        L=math.dist(a,b); n=max(1,int(L/step))
        for i in range(n): t=i/n; o.append(((a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t),acc+L*t,k))
        acc+=L
    o.append((pts[-1],acc,len(pts)-2)); return o
drops_v=[]; drops_t=[]; adds=[]; report=[]
for a in sys.argv[4:]:
    tx,ty=map(float,a.split(",")); vi=min(range(len(cu["vias"])),key=lambda i:math.hypot(cu["vias"][i]["x"]-tx,cu["vias"][i]["y"]-ty)); v=cu["vias"][vi]; net=v["net"]
    stubs=[]
    for ti,t in enumerate(cu["traces"]):
        if t["net"]!=net: continue
        p=[(q["x"],q["y"]) for q in t["pts"]]
        if math.dist(p[0],(v["x"],v["y"]))<1e-6: stubs.append((ti,p))
        elif math.dist(p[-1],(v["x"],v["y"]))<1e-6: stubs.append((ti,p[::-1]))
    assert len(stubs)==2
    best=None
    for a_,b_ in ((0,1),(1,0)):
        ta,pa=stubs[a_]; tb,pb=stubs[b_]
        far=pa[-1]
        fv=[j for j,o in enumerate(cu["vias"]) if j!=vi and o["net"]==net and math.dist((o["x"],o["y"]),far)<0.06]
        if not fv: continue
        F=(cu["vias"][fv[0]]["x"],cu["vias"][fv[0]]["y"]); Lb=cu["traces"][tb]["layer"]; wb=cu["traces"][tb]["w"]
        # does anything else of the net touch stub A or via vi? (stub A must be a pure link)
        widths=[w for w in map(float,os.environ.get("WIDTHS","0.3,0.2,0.15,0.1").split(",")) if w<=wb+1e-9]
        Rs=[r for r in walk(pb) if r[1]>0.05][:int(os.environ.get("NR",150))]
        for w in widths:
            for R in sorted(Rs,key=lambda r:r[1])[::3]:
                rr=route(cu,P,net,Lb,w,F,R[0],{ta,tb},{vi},[],pad=0.8,relax=0.006)
                if not rr: continue
                g,h=obstacles(cu,P,net,Lb,{ta,tb},{vi},[]); rr,s=optimize(rr,w,g,h,iters=8000)
                if s<=0: continue
                cand=(-w, plen(rr)-R[1]-plen(pa), dict(vi=vi,ta=ta,tb=tb,R=R,rr=rr,w=w,s=s,Lb=Lb,pb=pb,F=F))
                if best is None or cand[:2]<best[:2]: best=cand
                break
            if best: break
        if best: break
    if not best: report.append(dict(via=v.get("_orig_via_index"),net=net,result="FAILED")); print(report[-1],flush=True); continue
    c=best[2]; R=c["R"]; pb=c["pb"]; tb=cu["traces"][c["tb"]]
    rest=[R[0]]+pb[R[2]+1:]
    if c["w"]==tb["w"]:
        cu["traces"][c["tb"]]=dict(tb,pts=[{"x":x,"y":y} for x,y in c["rr"]+rest[1:]])
    else:
        cu["traces"][c["tb"]]=dict(tb,pts=[{"x":x,"y":y} for x,y in rest])
        adds.append(dict(tb,w=c["w"],pts=[{"x":x,"y":y} for x,y in c["rr"]]))
    drops_t.append(c["ta"]); drops_v.append(vi)
    report.append(dict(via=v.get("_orig_via_index"),net=net,removed_via=True,rerouted=c["Lb"],w=c["w"],orig_w=tb["w"],slack=round(c["s"],5),len_change=round(best[1],3)))
    print(report[-1],flush=True)
cu["traces"]=[t for i,t in enumerate(cu["traces"]) if i not in set(drops_t)]+adds
cu["vias"]=[o for i,o in enumerate(cu["vias"]) if i not in set(drops_v)]
json.dump(cu,open(out,"w"))
