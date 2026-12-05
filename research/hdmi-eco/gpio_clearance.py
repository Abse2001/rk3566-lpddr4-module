"""Remove the published GPIO14/GPIO15 clearance rounding shortfall locally."""
import json,copy
import geometry as G
R=G.R;O=R/'research/hdmi-eco';p=O/'eco-routed.json';d=json.loads(p.read_text())
baseline=json.loads((O/'baseline-board-data.json').read_text())
old=next(t for t in baseline['traces'] if t['net']=='CM4_GPIO14' and t['route'][0]['layer']=='top')
t=next(t for t in d['traces'] if t['net']=='CM4_GPIO14' and t['route'][0]['layer']=='top')
for i in [5,6]:t['route'][i]['y']=old['route'][i]['y']+.015
G.D=d;g=G.LineString([G.world(q) for q in t['route']]).buffer(t['route'][0]['width']/2,quad_segs=16)
bad=[(n,k,g.distance(h)) for l,n,h,k in G.items() if l=='top' and k!='pour' and n!='CM4_GPIO14' and g.distance(h)<.1-1e-6]
assert not bad,bad
p.write_text(json.dumps(d,separators=(',',':')))
(O/'si/gpio-clearance-fix.json').write_text(json.dumps({'net':'CM4_GPIO14','affected_route_vertices':[5,6],'world_y_shift_mm':.015,'original_route':old['route'],'foreign_copper_clearance':'PASS'},indent=2)+'\n')
print('GPIO14: two vertices shifted +0.015 mm in y; clearance PASS')
