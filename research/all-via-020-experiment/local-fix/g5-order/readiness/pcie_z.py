import json,math,sys,collections
sys.path.insert(0,'fullsim'); import field2d
from shapely.geometry import LineString,Point
cu=json.load(open('local-fix/g5/copper.json'))
PAIRS=[('PCIE20_RXP','PCIE20_RXN',85),('PCIE20_TXP','PCIE20_TXN',85),('PCIE20_TXP_C','PCIE20_TXN_C',85),('PCIE20_REFCLKP','PCIE20_REFCLKN',100)]
def lines(n): return [(t['layer'],t['w'],LineString([(p['x'],p['y']) for p in t['pts']])) for t in cu['traces'] if t['net']==n and len(t['pts'])>1]
for p,n,target in PAIRS:
    hist=collections.defaultdict(float); tot=0
    for net,other in ((p,n),(n,p)):
        O=lines(other)
        for L,w,ls in lines(net):
            k=max(1,int(ls.length/0.05))
            for i in range(k):
                q=ls.interpolate((i+.5)/k,normalized=True); seg=ls.length/k
                ds=[o.distance(q) for (L2,w2,o) in O if L2==L]
                d=min(ds) if ds else 9
                gap=d-w
                if d<0.6: z=field2d.pair(L,w,round(gap/0.01)*0.01)['zdiff']; tag='coupled'
                else: z=2*field2d.single(L,w)['z0']; tag='uncoupled'
                hist[(L,tag,round(z))]+=seg; tot+=seg
    lo,hi=target*0.9,target*1.1
    out=sum(v for (L,t,z),v in hist.items() if not lo<=z<=hi)
    print(f'{p[:-1]} target {target}+-10%: {tot/2:.1f} mm/leg, outside {100*out/tot:.0f}%')
    agg=collections.defaultdict(float)
    for (L,t,z),v in hist.items(): agg[(L,t,z)]+=v
    for k,v in sorted(agg.items(),key=lambda kv:-kv[1])[:6]: print('   ',k,f'{v/2:.2f} mm')
