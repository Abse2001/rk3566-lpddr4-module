"""Repair the independently observed ground-to-U1 pin381 readback discrepancy.
Uses exact rendered pad positions; moves only affected GND vertices, plus any
coincident GND vias/vertices, by 0.4 micrometre away from the foreign land.
Independent full DRC and actual rendered readback remain required.
"""
from pathlib import Path
import json,math,sys
from shapely.geometry import Point,LineString
from shapely.ops import nearest_points
G=Path(__file__).resolve().parent;sys.path.insert(0,str(G.parent));from geometry_inputs import load_pads
R=G.parents[2];source=Path(sys.argv[1]);dest=Path(sys.argv[2]);c=json.load(open(source));assert c.get('_use_rendered_pad_baseline');p=next(p for p in load_pads(R,c)['pads'] if p['ref']=='U1' and 'pin381' in p['names']);assert p['shape']=='circle';shape=Point(p['x'],p['y']).buffer(p['w']/2,24);records=[]
def worst():
 rows=[]
 for ti,t in enumerate(c['traces']):
  if t['net']!='GND' or t['layer']!=p['layer']:continue
  for k,(a,b) in enumerate(zip(t['pts'],t['pts'][1:])):
   line=LineString([(a['x'],a['y']),(b['x'],b['y'])]);gap=line.buffer(t['w']/2,8).distance(shape)
   rows.append((gap,ti,k,line))
 return min(rows,key=lambda r:r[0])
for it in range(4):
 gap,ti,k,line=worst()
 if gap>=.1:break
 t=c['traces'][ti];a,b=nearest_points(line,shape);vx,vy=a.x-b.x,a.y-b.y;norm=math.hypot(vx,vy);dx=.0004*vx/norm;dy=.0004*vy/norm;old=[(q['x'],q['y']) for q in t['pts'][k:k+2]];changed=0;via_ids=[]
 for trace in c['traces']:
  if trace['net']!='GND':continue
  for q in trace['pts']:
   if any(math.dist((q['x'],q['y']),xy)<1e-7 for xy in old):q['x']+=dx;q['y']+=dy;changed+=1
 for v in c['vias']:
  if v['net']=='GND' and any(math.dist((v['x'],v['y']),xy)<1e-6 for xy in old):v['x']+=dx;v['y']+=dy;via_ids.append(v.get('_orig_via_index'))
 records.append(dict(old_gap_mm=gap,original_trace_index=t.get('_orig_trace_index'),old_points=old,delta_mm=[dx,dy],changed_ground_vertices=changed,moved_ground_via_original_ids=via_ids))
final=worst()[0];assert final>=.1,final;dest.write_text(json.dumps(c)+'\n');dest.with_suffix('.rounding.json').write_text(json.dumps(dict(classification='Experimental correction of verified readback spacing, not a relaxed DRC mask',foreign_pad=p,changes=records,final_gap_mm=final),indent=2)+'\n');print(records,'final gap',final)
