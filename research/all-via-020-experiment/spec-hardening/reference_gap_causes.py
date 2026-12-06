from pathlib import Path
import json,re
from shapely.geometry import Point,LineString,Polygon
from shapely.ops import unary_union
from shapely.strtree import STRtree
G=Path(__file__).resolve().parent;R=G.parents[2];C=G/'ground-refilled-raw';c=json.load(open(C/'copper.json'));pl=json.load(open(C/'planes.json'));pd=json.load(open(R/'source/design/pads.json'));gnd=unary_union([Polygon([(p['x'],p['y']) for p in q['outer']], [[(p['x'],p['y']) for p in h] for h in q['holes']]).buffer(0) for q in pl if q['net']=='GND' and q['layer']=='inner4']);obs=[];info=[]
for i,v in enumerate(c['vias']+[dict(v,net='GND') for v in pd['footprintVias']]):
 if v['net']=='GND':continue
 obs.append(Point(v['x'],v['y']).buffer(max(v['hole']/2+.202,v['d']/2+.101),32));info.append(dict(kind='via',index=i,original_index=v.get('_orig_via_index'),net=v['net'],x=v['x'],y=v['y']))
for i,t in enumerate(c['traces']):
 if t['layer']!='inner4' or t['net']=='GND':continue
 obs.append(LineString([(p['x'],p['y']) for p in t['pts']]).buffer(t['w']/2+.101,12));info.append(dict(kind='trace',index=i,original_index=t.get('_orig_trace_index'),net=t['net'],width=t['w']))
tree=STRtree(obs);rows=[]
for i,t in enumerate(c['traces']):
 if t['layer']!='inner3' or not t['net'].startswith(('HDMI_TX_','MIPI_','PCIE20_')):continue
 limit=1.09 if t['net'].startswith('HDMI') else (.87 if t['net'].startswith('PCIE') else 1.45);line=LineString([(p['x'],p['y']) for p in t['pts']]);gap=line.difference(gnd)
 for part in getattr(gap,'geoms',[gap]):
  if part.length<=limit:continue
  causes=[]
  for j in tree.query(part.buffer(.001)):
   le=part.intersection(obs[j]).length
   if le>.001:causes.append(dict(info[j],intersection_length_mm=le))
  rows.append(dict(fast_net=t['net'],trace_index=i,original_trace_index=t.get('_orig_trace_index'),gap_mm=part.length,limit_mm=limit,points=list(part.coords),causes=sorted(causes,key=lambda r:-r['intersection_length_mm'])))
(G/'simulations/reference-gap-causes.json').write_text(json.dumps(rows,indent=2)+'\n')
for r in rows:print(r['fast_net'],round(r['gap_mm'],3),'causes:',r['causes'][:5])
