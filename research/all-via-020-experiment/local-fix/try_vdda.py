import json, sys, math
sys.path.insert(0,"local-fix"); from route1 import route, obstacles, optimize, slack
cu=json.load(open("local-fix/copper-s2.json")); P=json.load(open("spec-hardening/github-handoff-final/pads.json"))
NET="VDDA_0V9"; V=(10.68,-21.585); DT=set(range(995,1007)); DV={1002,1003}
newv=dict(cu["vias"][1002]); newv.update(x=V[0],y=V[1])
for tgt in ((cu["vias"][308]["x"],cu["vias"][308]["y"]),(cu["vias"][291]["x"],cu["vias"][291]["y"])):
  for layer in ["inner3","inner1","inner4","inner2"]:
    r=route(cu,P,NET,layer,0.1,V,tgt,DT,DV,[newv],pad=1.2,relax=0.006)
    if not r: print(layer,"none"); continue
    g,h=obstacles(cu,P,NET,layer,DT,DV,[newv])
    s0=slack(r,0.1,g,h); r2,s1=optimize(r,0.1,g,h,iters=20000)
    print(layer,tgt,"len",round(sum(math.dist(a,b) for a,b in zip(r2,r2[1:])),3),"verts",len(r2),"slack before",round(s0,5),"after",round(s1,5))
