"""All rule slacks (worst 6) for a via at x,y of net N, every layer, all copper except listed trace indices and the via itself."""
import json, math, sys
from shapely.geometry import Point, LineString, box
cu=json.load(open(sys.argv[1])); P=json.load(open(sys.argv[2])); vi=int(sys.argv[3]); x,y=map(float,sys.argv[4].split(",")); skip={int(a) for a in sys.argv[5:]}
net=cu["vias"][vi]["net"]; fv=[dict(v,net="GND") for v in P["footprintVias"]]
def pg(p): return Point(p["x"],p["y"]).buffer(p["w"]/2,32) if p["shape"]=="circle" else box(p["x"]-p["w"]/2,p["y"]-p["h"]/2,p["x"]+p["w"]/2,p["y"]+p["h"]/2)
c=Point(x,y); m=[]
for p in P["pads"]:
    if p["net"]!=net or p["net"] is None:
        d=pg(p).distance(c)
        if d<.6: m.append((round(d-.275,4),"pad",p["net"],p["layer"]))
for ti,t in enumerate(cu["traces"]):
    if ti in skip or t["net"]==net or len(t["pts"])<2: continue
    d=LineString([(q["x"],q["y"]) for q in t["pts"]]).distance(c)-t["w"]/2
    if d<.6: m.append((round(d-.275,4),"trace",t["net"],t["layer"],ti))
for i,o in enumerate(cu["vias"]+fv):
    if i==vi: continue
    d=math.hypot(o["x"]-x,o["y"]-y)
    if d<.8:
        m.append((round(d-o["hole"]/2-.275,4),"hole",o["net"],i))
        if o["net"]!=net: m.append((round(min(d-o["d"]/2-.275,d-o["d"]/2-.225),4),"land",o["net"],i))
print(sorted(m)[:6])
