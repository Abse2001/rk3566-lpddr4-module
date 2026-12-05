from geometry import *
from shapely.geometry import MultiPolygon
from shapely.ops import nearest_points
import copy
O=R/'research/hdmi-eco';d=json.loads((O/'eco-routed.json').read_text());parts=json.loads((O/'added-components.json').read_text())
clear=[];layercuts={}
for p in parts:
 for q in p['pads']:
  if q['net']!='GND':clear.append(box(*q['bounds']).buffer(.1,quad_segs=8))
baseline=json.loads((O/'baseline-board-data.json').read_text())
oldroutes={json.dumps(t['route'],sort_keys=True) for t in baseline['traces']}
for t in d['traces']:
 if json.dumps(t['route'],sort_keys=True) in oldroutes:continue
 if t['net']=='GND':continue
 layercuts.setdefault((t['route'][0]['layer'],t['net']),[]).append(LineString([world(q) for q in t['route']]).buffer(t['route'][0]['width']/2+.1,quad_segs=16))
for (layer,net),gs in layercuts.items():
 if layer=='top' and net!='GND':clear.extend(gs)
cut=unary_union(clear)
def keyhole(poly):
 ring=list(poly.exterior.coords)[:-1]
 holes=[list(r.coords)[:-1] for r in poly.interiors]
 holes.sort(key=lambda r:max(x for x,y in r),reverse=True)
 visible_area=poly.buffer(1e-8)
 while holes:
  hole=holes.pop(0);m=max(range(len(hole)),key=lambda i:hole[i][0]);M=hole[m]
  candidates=sorted(range(len(ring)),key=lambda i:math.dist(M,ring[i]))
  i=next((i for i in candidates if visible_area.covers(LineString([M,ring[i]]))),None)
  if i is None:raise RuntimeError('No visible keyhole vertex')
  P=ring[i];loop=hole[m:]+hole[:m]+[M]
  ring=ring[:i+1]+loop+[P]+ring[i+1:]
 return [{'x':round(x-16.5,7),'y':round(y+24,7)} for x,y in ring]
out=[];before=after=0;changed=0
oldviaxy={tuple(world(v)) for v in baseline['vias']}
via_holes=[(v['net'],Point(world(v)).buffer(v['d']/2+.155,quad_segs=24)) for v in d['vias'] if tuple(world(v)) not in oldviaxy]
for p in d['pours']:
 shape=Polygon([world(q) for q in p['outline']]).buffer(0)
 cuts=[]
 if p['layer']=='top' and p['net']=='GND':cuts.append(cut)
 for (layer,net),gs in layercuts.items():
  if layer==p['layer'] and net!=p['net']:cuts.extend(gs)
 for net,hole in via_holes:
  if p['net']!=net:cuts.append(hole)
 if not cuts:out.append(p);continue
 newer=shape.difference(unary_union(cuts));before+=shape.area;after+=newer.area
 if shape.equals(newer):out.append(p);continue
 changed+=1
 for q in getattr(newer,'geoms',[newer]):
  if q.area>1e-10:out.append(dict(p,outline=keyhole(q)))
d['pours']=out
(O/'eco-routed.json').write_text(json.dumps(d))
area=lambda data:sum(Polygon([world(q) for q in p['outline']]).buffer(0).area for p in data['pours'])
(O/'surface-fill-change.json').write_text(json.dumps({'changed_pours':changed,'last_run_removed_area_mm2':before-after,'cumulative_removed_area_mm2':area(baseline)-area(d),'new_vias_world':[world(v) for v in d['vias'] if tuple(world(v)) not in oldviaxy],'via_antipad_radius_mm':.28},indent=2))
print('Local clearances in',changed,'pours; removed',round(before-after,4),'mm2; via antipads outside protected reference areas')
