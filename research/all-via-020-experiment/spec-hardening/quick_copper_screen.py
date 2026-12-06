"""Fast diagnostic using the original native copper DRC, without plane/connectivity work.
Never acceptance evidence; run evaluate.py and full checks on the final candidate.
"""
from pathlib import Path
import json,sys,os
from shapely.geometry import Point
from shapely.strtree import STRtree
G=Path(__file__).resolve().parent;R=G.parents[2];cp=Path(sys.argv[1]).resolve();missing=G/'__no_planes_diagnostic__.json';assert not missing.exists();os.environ['COPPER']=str(cp);os.environ['PLANES']=str(missing);p=R/'source/check.py';g=dict(__file__=str(p),__name__='diagnostic');exec(compile(p.read_text().split('# ---------- connectivity ----------')[0],str(p),'exec'),g);rows=[]
for layer,items in g['by_layer'].items():
 tree=STRtree([x[2] for x in items])
 for vi,v in enumerate(g['allvias']):
  hole=Point(v['x'],v['y']).buffer(v['hole']/2,24)
  for j in tree.query(hole.buffer(.2)):
   it=items[j]
   if it[1]==v['net'] or not(layer.startswith('inner') or it[3]=='trace'):continue
   gap=hole.distance(it[2])
   if gap<.2-1e-4:rows.append(dict(via_index=vi,net=v['net'],layer=layer,other_kind=it[3],other_net=it[1],gap_mm=gap))
r=dict(classification='DIAGNOSTIC ONLY. Planes and connectivity excluded; not full DRC acceptance.',copper_faults=g['viol'],factory_affected_vias=len({r['via_index'] for r in rows}),factory_comparisons=len(rows),factory_rows=rows);print(json.dumps(r,indent=2));
if len(sys.argv)>2:Path(sys.argv[2]).write_text(json.dumps(r,indent=2)+'\n')
