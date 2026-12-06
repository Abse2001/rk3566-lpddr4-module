"""Correct nearest-plane screening for the selected 1.2mm layer depths.
Same original edge-length threshold; geometry screening, not full-wave signoff.
"""
from pathlib import Path
import json,re,math,sys
from shapely.geometry import LineString,Polygon
from shapely.ops import unary_union
G=Path(__file__).resolve().parent;C=G/(sys.argv[1] if len(sys.argv)>1 else 'ddr-checked');cu=json.load(open(C/'copper.json'));pl=json.load(open(C/'planes.json'));Z={'top':0,'inner1':.111,'inner2':.227,'inner3':.975,'inner4':1.090,'bottom':1.181};FAST=re.compile(r'^(HDMI_TX_[CD]|MIPI_|PCIE20_|USB_OTG0_D|EMMC_|CM4_SD_)');TR={'HDMI_TX':75,'PCIE20':60,'MIPI':100,'USB_OTG0':500,'EMMC':400,'CM4_SD':400}
def limit(n):return next((round(.1*t*.145,2) for k,t in TR.items() if n.startswith(k)),1.)
planes={}
for layer in ['inner1','inner2','inner4']:
 ps=[Polygon([(q['x'],q['y']) for q in p['outer']], [[(q['x'],q['y']) for q in h] for h in p['holes']]).buffer(0) for p in pl if p['layer']==layer];planes[layer]=unary_union(ps)
rows=[];total=0.;uncovered=0.
for t in cu['traces']:
 if t['layer']!='inner3' or not FAST.match(t['net']) or len(t['pts'])<2:continue
 line=LineString([(q['x'],q['y']) for q in t['pts']]);total+=line.length
 # Both reference candidates are retained for comparison; the closer ground plane is primary.
 for layer in ['inner4','inner2']:
  gap=line.difference(planes[layer]);uncovered+=gap.length if layer=='inner4' else 0
  for g in getattr(gap,'geoms',[gap]):
   if g.is_empty or g.length<limit(t['net'])/2:continue
   p=g.interpolate(.5,normalized=True);rows.append(dict(net=t['net'],reference_layer=layer,reference_separation_mm=abs(Z[t['layer']]-Z[layer]),gap_length_mm=g.length,limit_mm=limit(t['net']),hard_limit_exceeded=g.length>limit(t['net']),midpoint=[p.x,p.y]))
primary=[r for r in rows if r['reference_layer']=='inner4'];bad=[r for r in primary if r['hard_limit_exceeded']];out=dict(classification='Unchanged original edge-length heuristic applied to actual nearest reference, not a compliance/EM solution',nearest_reference='inner4',nearest_separation_mm=.115,old_reference='inner2',old_separation_mm=.748,total_fast_inner3_mm=total,uncovered_primary_reference_mm=uncovered,primary_hard_failures=len(bad),primary_warnings=len(primary)-len(bad),level='FAIL' if bad else ('WARN' if primary else 'PASS'),results=sorted(rows,key=lambda r:(r['reference_layer'],-r['gap_length_mm'])));(C/'reference-12mm.json').write_text(json.dumps(out,indent=2)+'\n');print(json.dumps({k:v for k,v in out.items() if k!='results'},indent=2));print('Worst primary gaps:',sorted(primary,key=lambda r:-r['gap_length_mm'])[:8])
