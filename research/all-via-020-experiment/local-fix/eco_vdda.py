"""VDDA_0V9 island re-feed (replaces failing vias 1023/1024 = indices 1002/1003 here).
New via at the legal BGA interstitial (10.735,-21.59) on the bottom chain; inner2 0.1 mm trace from it to the island's
via-in-pad 308 (vertices optimised for exact clearance); vias 1002/1003 and the hop between them removed."""
import json, sys, math
sys.path.insert(0, __file__.rsplit("/",1)[0]); from route1 import route, obstacles, optimize, slack
cu=json.load(open(sys.argv[1])); P=json.load(open(sys.argv[2])); out=sys.argv[3]
NET="VDDA_0V9"; V=(10.735,-21.59); DT=set(range(995,1007)); DV={1002,1003}
for ti in DT: assert cu["traces"][ti]["net"]==NET
for vi in DV: assert cu["vias"][vi]["net"]==NET
assert abs(cu["vias"][1002]["x"]-10.6798)<1e-4 and abs(cu["vias"][1003]["x"]-11.3298)<1e-4
j=cu["traces"][994]["pts"][-1]; J=(j["x"],j["y"])
T=(cu["vias"][308]["x"],cu["vias"][308]["y"])
best=None
for V in [(10.735,-21.59),(10.68,-21.645),(10.73,-21.595),(10.69,-21.635)]:
  newv=dict(cu["vias"][1002]); newv.update(x=V[0],y=V[1]); newv["_eco"]="vdda-refeed"
  for rl in (0.006,0.004,0.008,0.003):
    r=route(cu,P,NET,"inner2",0.1,V,T,DT,DV,[newv],pad=1.2,relax=rl)
    if not r: continue
    g,h=obstacles(cu,P,NET,"inner2",DT,DV,[newv]); r,s=optimize(r,0.1,g,h,iters=20000); print(V,rl,"inner2 slack",round(s,5),"len",round(sum(math.dist(a,b) for a,b in zip(r,r[1:])),3))
    if s>0: best=(V,newv,r,s); break
  if best: break
V,newv,r,s=best
gb,hb=obstacles(cu,P,NET,"bottom",DT,DV,[newv]); sb=slack([J,V],0.1,gb,hb); print("bottom stub slack",round(sb,5))
assert s>0 and sb>0
base=dict(cu["traces"][995])
keep=[t for i,t in enumerate(cu["traces"]) if i not in DT]
keep.append(dict(base,layer="bottom",w=0.1,pts=[{"x":J[0],"y":J[1]},{"x":V[0],"y":V[1]}]))
keep.append(dict(base,layer="inner2",w=0.1,pts=[{"x":x,"y":y} for x,y in r]))
cu["traces"]=keep; cu["vias"]=[v for i,v in enumerate(cu["vias"]) if i not in DV]+[newv]
json.dump(cu,open(out,"w"))
