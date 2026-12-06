"""Add collinear control points near failing factory-rule via clearances.
This seed changes no physical copper shape; it gives local shoves room to bend
short affected sections instead of translating an entire long DDR segment.
"""
from pathlib import Path
import json,math
from shapely.geometry import Point,LineString
G=Path(__file__).resolve().parent;C=G/'clock-common-3ps-checked';c=json.load(open(C/'copper.json'));rs=json.load(open(C/'evaluation.json'))['remaining'];ids={r['via_index'] for r in rs if r['layer'].startswith('inner') or r['other_kind']=='trace'};vs=[c['vias'][i] for i in ids];changed=[]
for i,t in enumerate(c['traces']):
 if t['net'] in ['HDMI_TX_CLKP','HDMI_TX_CLKN']:continue
 old=t['pts'];new=[old[0]]
 for a,b in zip(old,old[1:]):
  line=LineString([(a['x'],a['y']),(b['x'],b['y'])]);le=line.length;ts=set()
  if le>.5:
   for v in vs:
    if v['net']==t['net']:continue
    p=Point(v['x'],v['y'])
    if line.distance(p)>.6:continue
    pos=line.project(p)
    for delta in [-.75,-.5,-.25,0,.25,.5,.75]:
     at=pos+delta
     if 1e-5<at<le-1e-5:ts.add(at/le)
  for u in sorted(ts):new.append(dict(x=a['x']+u*(b['x']-a['x']),y=a['y']+u*(b['y']-a['y'])))
  new.append(b)
 if len(new)>len(old):
  before=LineString([(p['x'],p['y']) for p in old]);after=LineString([(p['x'],p['y']) for p in new]);assert before.hausdorff_distance(after)<1e-10
  changed.append(dict(trace_index=i,original_trace_index=t.get('_orig_trace_index'),net=t['net'],added_points=len(new)-len(old)));t['pts']=new
(G/'factory-subdivided-seed.json').write_text(json.dumps(c)+'\n');(G/'factory-subdivision.json').write_text(json.dumps(dict(physical_copper_shape_changed=False,via_indices=sorted(ids),traces=changed),indent=2)+'\n');print(changed)
