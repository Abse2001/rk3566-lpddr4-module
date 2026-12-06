"""For each via: over a 0.01 grid within R, the best spot for the via if every movable trace could be moved away.
Reports the binding constraint (pad hole gap, fixed-net copper, other drilled hole) at the best spot."""
import json, math, sys
from shapely.geometry import Point, LineString, box
from shapely.strtree import STRtree
cu=json.load(open(sys.argv[1])); P=json.load(open(sys.argv[2])); R=float(sys.argv[3])
FIX=("DDR_","HDMI_TX_D","HDMI_TX_CLK","MIPI_","PCIE20_","USB_OTG0_D","GND_")
fv=[dict(v,net="GND") for v in P["footprintVias"]]
def pg(p): return Point(p["x"],p["y"]).buffer(p["w"]/2,24) if p["shape"]=="circle" else box(p["x"]-p["w"]/2,p["y"]-p["h"]/2,p["x"]+p["w"]/2,p["y"]+p["h"]/2)
pads=[(p["net"],pg(p),p["layer"]) for p in P["pads"]]; pt=STRtree([g for _,g,_ in pads])
fx=[(t["net"],LineString([(q["x"],q["y"]) for q in t["pts"]]).buffer(t["w"]/2,8)) for t in cu["traces"] if t["net"].startswith(FIX) and len(t["pts"])>1]; ft=STRtree([g for _,g in fx])
for a in sys.argv[4:]:
    tx,ty=map(float,a.split(",")); vi=min(range(len(cu["vias"])),key=lambda i:math.hypot(cu["vias"][i]["x"]-tx,cu["vias"][i]["y"]-ty)); v=cu["vias"][vi]; net=v["net"]
    allv=[o for i,o in enumerate(cu["vias"]+fv) if i!=vi]; vt=STRtree([Point(o["x"],o["y"]) for o in allv])
    best=None; n=int(R/0.01)
    for i in range(-n,n+1):
        for j in range(-n,n+1):
            x,y=tx+i*.01,ty+j*.01; c=Point(x,y); m=[]
            for k in pt.query(c.buffer(.5)):
                nn,g,l=pads[k]
                if nn is None or nn!=net: m.append((g.distance(c)-.075-.2,"pad "+str(nn)+" "+l))
            for k in ft.query(c.buffer(.5)):
                nn,g=fx[k]; m.append((g.distance(c)-.075-.2,"fixed "+nn))
            for k in vt.query(c.buffer(.6)):
                o=allv[k]; m.append((math.hypot(o["x"]-x,o["y"]-y)-o["hole"]/2-.075-.2,"hole "+o["net"]))
                if o["net"]!=net: m.append((math.hypot(o["x"]-x,o["y"]-y)-o["d"]/2-.125-.1,"land "+o["net"]))
            w=min(m) if m else (9,"")
            if best is None or w[0]>best[0][0]: best=(w,x,y)
    m=best; print(vi,net,"best slack %.3f at (%.3f,%.3f) moved %.3f binding %s"%(m[0][0],m[1],m[2],math.hypot(m[1]-tx,m[2]-ty),m[0][1]))
