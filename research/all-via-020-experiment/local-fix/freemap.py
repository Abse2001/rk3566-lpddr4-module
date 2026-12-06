import json, sys, numpy as np, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
sys.path.insert(0,"local-fix"); import route1
from scipy.ndimage import label
cu=json.load(open("local-fix/copper-s2.json")); P=json.load(open("spec-hardening/github-handoff-final/pads.json"))
# monkeypatch: capture free mask
import types
src=open("local-fix/route1.py").read().replace("    if not free[ca[1],ca[0]]","    global LAST; LAST=(free.copy(),x0,y0,res,ca,cb)\n    if not free[ca[1],ca[0]]")
ns={}; exec(compile(src,"r1","exec"),ns)
fig,axs=plt.subplots(1,4,figsize=(28,10))
for ax,layer in zip(axs,["inner3","inner1","inner4","inner2"]):
    r=ns["route"](cu,P,"VDDA_0V9",layer,0.1,(10.68,-21.585),(11.014,-18.637),set(range(995,1007)),{1002,1003},[],pad=2.0)
    free,x0,y0,res,ca,cb=ns["LAST"]; lab,_=label(free)
    ax.imshow(np.where(free,1,0)+np.where(lab==lab[ca[1],ca[0]],1,0)+np.where(lab==lab[cb[1],cb[0]],2,0),origin="lower",extent=[x0,x0+free.shape[1]*res,y0,y0+free.shape[0]*res],cmap="viridis")
    ax.set_title(f"{layer} routed={r is not None}")
plt.savefig("local-fix/freemap.png",dpi=70,bbox_inches="tight")
