# fast inner3 trace length lying under the plane moat of a non-ground inner2 / inner4 trace, and uncovered stretches
import json,re,sys,collections
from shapely.geometry import LineString,Polygon
from shapely.ops import unary_union
from shapely.strtree import STRtree
F=sys.argv[1]; cu=json.load(open(F+'/copper.json')); pl=json.load(open(F+'/planes.json'))
FAST=re.compile(r"^(HDMI_TX_[CD]|MIPI_|PCIE20_|USB_OTG0_D|EMMC_|CM4_SD_)")
fast=[(t['net'],LineString([(q['x'],q['y']) for q in t['pts']])) for t in cu['traces'] if t['layer']=='inner3' and FAST.match(t['net']) and len(t['pts'])>1]
ft=STRtree([g for _,g in fast])
for L in ('inner2','inner4'):
    res=collections.defaultdict(float)
    for t in cu['traces']:
        if t['layer']!=L or t['net']=='GND' or len(t['pts'])<2: continue
        g=LineString([(q['x'],q['y']) for q in t['pts']]).buffer(t['w']/2+0.2)
        for i in ft.query(g):
            x=fast[i][1].intersection(g).length
            if x>0: res[t['net']]+=x
    print(F,L,'fast length under slow moats: %.1f mm'%sum(res.values()),'top:',[(k,round(v,1)) for k,v in sorted(res.items(),key=lambda x:-x[1])[:6]])
i2=unary_union([Polygon([(a['x'],a['y']) for a in q['outer']],[[(a['x'],a['y']) for a in h] for h in q['holes']]).buffer(0) for q in pl if q['layer']=='inner2'])
tot=0; long_=[]; flen=0
for n,g in fast:
    flen+=g.length; u=g.difference(i2)
    for p in (u.geoms if hasattr(u,'geoms') else [u]):
        if p.length>0: tot+=p.length
        if p.length>=1.0: long_.append((round(p.length,1),n))
print(F,'fast inner3 length %.0f mm; without inner2 copper above: %.1f mm; stretches >= 1 mm: %d (%.1f mm), longest %s'%(flen,tot,len(long_),sum(x for x,_ in long_),sorted(long_,reverse=True)[:4]))
