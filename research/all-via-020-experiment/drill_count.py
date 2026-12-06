from pathlib import Path
import json,math,sys
from shapely.geometry import Point
from shapely.strtree import STRtree
R=Path(__file__).resolve().parents[2];p=json.loads((R/'source/design/pads.json').read_text());cu=json.loads(Path(sys.argv[1]).read_text());vs=cu['vias']+[dict(v,net='GND') for v in p['footprintVias']];by={};duplicates=[]
for i,v in enumerate(vs):
 k=(v['net'],round(v['x'],7),round(v['y'],7),v['d'],v['hole'])
 if k in by:duplicates.append(i)
 else:by[k]=i
indices=list(by.values());tree=STRtree([Point(vs[i]['x'],vs[i]['y']) for i in indices]);bad=[]
for ii,i in enumerate(indices):
 v=vs[i]
 for jj in tree.query(Point(v['x'],v['y']).buffer(.8)):
  if jj<=ii:continue
  j=indices[jj];w=vs[j];d=math.hypot(v['x']-w['x'],v['y']-w['y'])-(v['hole']+w['hole'])/2
  if d<.2-1e-4:bad.append(dict(a=i,b=j,gap_mm=d,net_a=v['net'],net_b=w['net'],a_xy=[v['x'],v['y']],b_xy=[w['x'],w['y']]))
out=dict(duplicate_logical_vias_at_same_physical_hole=duplicates,physical_drill_spacing_violations=bad)
if len(sys.argv)>2:Path(sys.argv[2]).write_text(json.dumps(out,indent=2)+'\n')
print('Physical drill-spacing violations',len(bad),'logical duplicates',len(duplicates));print(json.dumps(bad[:15],indent=2))
