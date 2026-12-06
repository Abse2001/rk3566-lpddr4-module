"""Connectivity of one net (traces, vias, pads; touching geometry) with selected vias removed."""
import json, sys, itertools
from shapely.geometry import Point, LineString, box
cu=json.load(open(sys.argv[1])); P=json.load(open(sys.argv[2])); net=sys.argv[3]; drop={int(x) for x in sys.argv[4:]}
def pg(p): return Point(p["x"],p["y"]).buffer(p["w"]/2,24) if p["shape"]=="circle" else box(p["x"]-p["w"]/2,p["y"]-p["h"]/2,p["x"]+p["w"]/2,p["y"]+p["h"]/2)
L=["top","inner1","inner2","inner3","inner4","bottom"]
nodes=[]
for p in P["pads"]:
    if p["net"]==net: nodes.append(("pad %s %.3f,%.3f %s"%(p["ref"],p["x"],p["y"],p["layer"]),{p["layer"]},pg(p)))
for t in cu["traces"]:
    if t["net"]==net: nodes.append(("trace",{t["layer"]},LineString([(q["x"],q["y"]) for q in t["pts"]]).buffer(t["w"]/2,8) if len(t["pts"])>1 else Point(t["pts"][0]["x"],t["pts"][0]["y"]).buffer(t["w"]/2)))
for i,v in enumerate(cu["vias"]):
    if v["net"]==net and i not in drop: nodes.append(("via %d"%i,set(L),Point(v["x"],v["y"]).buffer(v["d"]/2,16)))
for i,v in enumerate(P["footprintVias"]):
    pass
for k,pr in enumerate(cu.get("_extra_pours",[])):
    if pr.get("net")==net: print("pour",pr.keys())
par=list(range(len(nodes)))
def f(a):
    while par[a]!=a: par[a]=par[par[a]]; a=par[a]
    return a
for a,b in itertools.combinations(range(len(nodes)),2):
    if nodes[a][1]&nodes[b][1] and nodes[a][2].distance(nodes[b][2])<1e-6: par[f(a)]=f(b)
groups={}
for i,n in enumerate(nodes):
    if not n[0].startswith("trace"): groups.setdefault(f(i),[]).append(n[0])
print(len(groups),"groups")
for g in groups.values(): print("  ",len(g),[x for x in g if x.startswith("pad")][:8])
