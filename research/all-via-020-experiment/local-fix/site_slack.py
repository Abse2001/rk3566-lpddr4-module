"""Best via spots near each via counting ALL foreign copper (no shoving): list top spots by slack."""
import json, math, sys
from shapely.geometry import Point, LineString, box
from shapely.strtree import STRtree
cu=json.load(open(sys.argv[1])); P=json.load(open(sys.argv[2])); R=float(sys.argv[3])
fv=[dict(v,net="GND") for v in P["footprintVias"]]
def pg(p): return Point(p["x"],p["y"]).buffer(p["w"]/2,24) if p["shape"]=="circle" else box(p["x"]-p["w"]/2,p["y"]-p["h"]/2,p["x"]+p["w"]/2,p["y"]+p["h"]/2)
G=[(p["net"],pg(p),"pad "+p["layer"]) for p in P["pads"]]+[(t["net"],LineString([(q["x"],q["y"]) for q in t["pts"]]).buffer(t["w"]/2,8),"tr "+t["layer"]) for t in cu["traces"] if len(t["pts"])>1]
T=STRtree([g for _,g,_ in G])
for a in sys.argv[4:]:
    tx,ty=map(float,a.split(",")); vi=min(range(len(cu["vias"])),key=lambda i:math.hypot(cu["vias"][i]["x"]-tx,cu["vias"][i]["y"]-ty)); net=cu["vias"][vi]["net"]
    allv=[o for i,o in enumerate(cu["vias"]+fv) if i!=vi]
    res=[]; n=int(R/.01)
    for i in range(-n,n+1):
        for j in range(-n,n+1):
            x,y=tx+i*.01,ty+j*.01; c=Point(x,y); m=[(1,"")]
            for k in T.query(c.buffer(.5)):
                nn,g,kind=G[k]
                if nn is None or nn!=net:
                    d=g.distance(c); m.append((min(d-.275, d-.225),kind+" "+str(nn)))
            for o in allv:
                d=math.hypot(o["x"]-x,o["y"]-y)
                if d<.7:
                    m.append((d-o["hole"]/2-.275,"hole "+o["net"]))
                    if o["net"]!=net: m.append((d-o["d"]/2-.275,"land "+o["net"]))
            res.append((min(m),x,y))
    res.sort(key=lambda r:-r[0][0])
    print(vi,net,[("%.3f"%r[0][0],round(r[1],3),round(r[2],3),round(math.hypot(r[1]-tx,r[2]-ty),2),r[0][1]) for r in res[:4]])
