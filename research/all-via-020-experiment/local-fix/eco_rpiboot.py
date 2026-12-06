"""CM4_nRPIBOOT via (orig 1295): neck the VCC_1V8 0.3 mm bottom trace leaving via 1242 toward it to NECK mm for the
first NL mm, then move the nRPIBOOT via (with its stub ends) to the best spot found by exact search."""
import json, sys, math, os
from shapely.geometry import Point, LineString, box
cu=json.load(open(sys.argv[1])); P=json.load(open(sys.argv[2])); out=sys.argv[3]
NECK=float(os.environ.get("NECK",0.15)); NL=float(os.environ.get("NL",0.2))
def vfind(x,y): i=min(range(len(cu["vias"])),key=lambda j:math.hypot(cu["vias"][j]["x"]-x,cu["vias"][j]["y"]-y)); assert math.hypot(cu["vias"][i]["x"]-x,cu["vias"][i]["y"]-y)<1e-3; return i
iv=vfind(21.8677,-14.0949); ig=vfind(21.6121,-14.435); G=(cu["vias"][ig]["x"],cu["vias"][ig]["y"])
tis=[i for i,t in enumerate(cu["traces"]) if t["net"]=="VCC_1V8" and t["w"]>0.29 and len(t["pts"])>1 and (math.dist((t["pts"][0]["x"],t["pts"][0]["y"]),G)<1e-6 or math.dist((t["pts"][-1]["x"],t["pts"][-1]["y"]),G)<1e-6)]
print("traces at via",[(i,cu["traces"][i]["layer"]) for i in tis])
for ti in tis:
    t=cu["traces"][ti]; pts=[(q["x"],q["y"]) for q in t["pts"]]
    if math.dist(pts[0],G)>1e-6: pts=pts[::-1]
    nl=float(os.environ.get('NL2',NL)) if any(math.dist(p,(21.277,-14.0))<2e-3 for p in pts) else NL
    acc=0; neck=[pts[0]]; rest=None
    for k in range(len(pts)-1):
        a_,b_=pts[k],pts[k+1]; L=math.dist(a_,b_)
        if acc+L>=nl:
            f=(nl-acc)/L; Q=(a_[0]+(b_[0]-a_[0])*f,a_[1]+(b_[1]-a_[1])*f); neck.append(Q); rest=[Q]+pts[k+1:]; break
        neck.append(b_); acc+=L
    if rest is None: cu["traces"][ti]=dict(t,w=NECK); print("whole trace necked",ti,round(acc,3)); continue
    cu["traces"][ti]=dict(t,pts=[{"x":x,"y":y} for x,y in rest])
    cu["traces"].append(dict(t,w=NECK,pts=[{"x":x,"y":y} for x,y in neck]))
json.dump(cu,open(out,"w"))
