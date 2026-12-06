"""Insert collinear local control points without changing physical copper."""
from pathlib import Path
import sys,json,os
from shapely.geometry import Point,LineString
source,dest=map(Path,sys.argv[1:3]);ids={int(x) for x in sys.argv[3].split(',')};c=json.load(open(source));targets=[v for v in c['vias'] if v.get('_orig_via_index') in ids];assert len(targets)==len(ids);changes=[]
allowed={n for n in os.environ.get('CONTROL_NETS','').split(',') if n}
for t in c['traces']:
 if allowed and t['net'] not in allowed:continue
 old=t['pts'];new=[old[0]]
 for a,b in zip(old,old[1:]):
  line=LineString([(a['x'],a['y']),(b['x'],b['y'])]);le=line.length;cuts=set()
  if le>.5:
   for v in targets:
    if v['net']==t['net']:continue
    p=Point(v['x'],v['y'])
    if line.distance(p)>.6:continue
    pos=line.project(p)
    for delta in [-.75,-.5,-.25,0,.25,.5,.75]:
     if 1e-5<pos+delta<le-1e-5:cuts.add((pos+delta)/le)
  for u in sorted(cuts):new.append(dict(x=a['x']+u*(b['x']-a['x']),y=a['y']+u*(b['y']-a['y'])))
  new.append(b)
 if len(new)>len(old):
  assert LineString([(p['x'],p['y']) for p in old]).hausdorff_distance(LineString([(p['x'],p['y']) for p in new]))<1e-10
  changes.append(dict(original_trace_index=t.get('_orig_trace_index'),net=t['net'],added_points=len(new)-len(old)));t['pts']=new
c['_hard_outer_orig_vias']=sorted(set(c.get('_hard_outer_orig_vias',[]))|ids);dest.write_text(json.dumps(c)+'\n');dest.with_suffix('.controls.json').write_text(json.dumps(dict(physical_shape_changed=False,target_original_vias=sorted(ids),traces=changes),indent=2)+'\n');print(changes)
