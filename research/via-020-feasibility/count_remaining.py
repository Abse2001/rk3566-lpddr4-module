from pathlib import Path
import json,os
from shapely.geometry import Point
from shapely.strtree import STRtree
from collections import defaultdict
R=Path(__file__).resolve().parents[2];O=R/'research/via-020-feasibility';os.environ['COPPER']=str(O/'candidate-copper.json');os.environ['PLANES']=str(O/'candidate-planes.json')
s=(R/'source/check.py').read_text().split('# ---------- DRC ----------')[0];g={'__file__':str(R/'source/check.py')};exec(s,g);by=defaultdict(list)
for it in g['items']:by[it[0]].append(it)
affected=set();rows=0
for l,its in by.items():
 tree=STRtree([x[2] for x in its])
 for vi,v in enumerate(g['allvias']):
  hole=Point(v['x'],v['y']).buffer(v['hole']/2,12)
  for j in tree.query(hole.buffer(.2)):
   it=its[j]
   if it[1]==v['net'] or not(l.startswith('inner') or it[3]=='trace'):continue
   if hole.distance(it[2])<.2-1e-4:affected.add(vi);rows+=1
print('remaining affected vias',len(affected),'comparisons',rows)
p=O/'candidate-verification.json';a=json.loads(p.read_text());a['remaining_affected_vias']=len(affected);a['remaining_applicable_clearance_comparisons']=rows;p.write_text(json.dumps(a,indent=2)+'\n')
