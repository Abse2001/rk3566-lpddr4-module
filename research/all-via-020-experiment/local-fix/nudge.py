"""Joint nudge of a few vias (with the end segments of the traces ending on them) to maximise the minimum exact slack
of: via hole to foreign copper (0.2), hole to hole (0.2), land/trace to foreign copper (0.1), trace to foreign hole (0.2).
Usage: python3 nudge.py <copper> <pads> <out> idx[,idx...] [maxmove]"""
import json, sys, math
from shapely.geometry import Point, LineString, box
cu=json.load(open(sys.argv[1])); P=json.load(open(sys.argv[2])); out=sys.argv[3]
M=[int(i) for i in sys.argv[4].split(",")]; MAXM=float(sys.argv[5]) if len(sys.argv)>5 else 0.1
L6=["top","inner1","inner2","inner3","inner4","bottom"]
def pg(p): return Point(p["x"],p["y"]).buffer(p["w"]/2,48) if p["shape"]=="circle" else box(p["x"]-p["w"]/2,p["y"]-p["h"]/2,p["x"]+p["w"]/2,p["y"]+p["h"]/2)
cx=sum(cu["vias"][i]["x"] for i in M)/len(M); cy=sum(cu["vias"][i]["y"] for i in M)/len(M); near=lambda x,y: abs(x-cx)<2 and abs(y-cy)<2
att={i:[] for i in M}   # (trace idx, end k)
for ti,t in enumerate(cu["traces"]):
    for i in M:
        v=cu["vias"][i]
        if t["net"]!=v["net"]: continue
        for k in (0,len(t["pts"])-1):
            if abs(t["pts"][k]["x"]-v["x"])<1e-6 and abs(t["pts"][k]["y"]-v["y"])<1e-6: att[i].append((ti,k))
moved_t={ti for i in M for ti,_ in att[i]}
static=[]  # (net, layer or None=all, geom, kind)
for p in P["pads"]:
    if near(p["x"],p["y"]): static.append((p["net"],p["layer"],pg(p),"pad"))
for ti,t in enumerate(cu["traces"]):
    if ti in moved_t or len(t["pts"])<2: continue
    if any(near(q["x"],q["y"]) for q in t["pts"]) or LineString([(q["x"],q["y"]) for q in t["pts"]]).intersects(box(cx-2,cy-2,cx+2,cy+2)):
        static.append((t["net"],t["layer"],LineString([(q["x"],q["y"]) for q in t["pts"]]).buffer(t["w"]/2,16),"trace"))
svias=[(o["net"],o["x"],o["y"],o["d"]/2,o["hole"]/2) for i,o in enumerate(cu["vias"]+[dict(v,net="GND") for v in P["footprintVias"]]) if i not in M and near(o["x"],o["y"])]
def fo(a,b): return a is None or b is None or a!=b
def state(pos):
    vias=[(cu["vias"][i]["net"],pos[i][0],pos[i][1],cu["vias"][i]["d"]/2,cu["vias"][i]["hole"]/2) for i in M]
    segs=[]
    for i in M:
        for ti,k in att[i]:
            t=cu["traces"][ti]; pts=[(q["x"],q["y"]) for q in t["pts"]]; pts[k]=pos[i]
            seg=[pts[k],pts[k-1]] if k>0 else [pts[0],pts[1]]
            segs.append((t["net"],t["layer"],LineString(seg),t["w"]/2))
    return vias,segs
def slack(pos):
    vias,segs=state(pos); m=9; why=None; pen=0.0
    def upd(s,w):
        nonlocal m,why,pen
        if s<TGT: pen+=s-TGT
        if s<m: m=s; why=w
    for (n,x,y,R,h) in vias:
        c=Point(x,y)
        for (sn,sl,g,kind) in static:
            if fo(n,sn): upd(g.distance(c)-h-.2,("hole-"+kind,sn,sl))
        for (sn,sx,sy,sR,sh) in svias+[vv for vv in vias if vv[1:3]!=(x,y)]:
            d=math.hypot(sx-x,sy-y); upd(d-h-sh-.2,("hole-hole",sn))
            if fo(n,sn): upd(d-h-sR-.2,("hole-land",sn)); upd(d-R-sh-.2,("land-hole",sn))
        for (sn,sl,ls,hw) in segs:
            if fo(n,sn): upd(ls.distance(c)-hw-h-.2,("hole-seg",sn,sl))
    for (n,l,ls,hw) in segs:
        for (sn,sl,g,kind) in static:
            if fo(n,sn) and (sl==l): upd(ls.distance(g)-hw-.1+1e-4,("seg-"+kind,sn,l))
        for (sn,sx,sy,sR,sh) in svias:
            if fo(n,sn): d=ls.distance(Point(sx,sy)); upd(d-hw-sR-.1+1e-4,("seg-land",sn)); upd(d-hw-sh-.2,("seg-hole",sn))
        for (n2,l2,ls2,hw2) in segs:
            if l2==l and fo(n,n2): upd(ls.distance(ls2)-hw-hw2-.1,("seg-seg",n2,l))
    return (pen if SOFT else m),why,m
pos={i:(cu["vias"][i]["x"],cu["vias"][i]["y"]) for i in M}; orig=dict(pos)
import os; TGT=0.002; SOFT=bool(int(os.environ.get("SOFT","0")))
best,why,mm=slack(pos); print("start",round(mm,5),why)
step=0.01
while step>1e-5:
    imp=False
    for i in M:
        for dx,dy in ((step,0),(-step,0),(0,step),(0,-step),(step,step),(-step,-step),(step,-step),(-step,step)):
            q=dict(pos); q[i]=(pos[i][0]+dx,pos[i][1]+dy)
            if math.dist(q[i],orig[i])>MAXM: continue
            s,w,m2=slack(q)
            if s>best+1e-9: best,why,pos,imp,mm=s,w,q,True,m2
    if not imp: step/=2
print("end",round(mm,5),why,{i:(round(pos[i][0]-orig[i][0],4),round(pos[i][1]-orig[i][1],4)) for i in M})
if mm>0.0005:
    for i in M:
        for ti,k in att[i]: cu["traces"][ti]["pts"][k]={"x":pos[i][0],"y":pos[i][1]}
        cu["vias"][i]["x"],cu["vias"][i]["y"]=pos[i]
    json.dump(cu,open(out,"w")); print("WROTE")
