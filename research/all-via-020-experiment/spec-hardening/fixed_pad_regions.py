"""Diagnose strict through-via placement regions with fixed component lands.
This tests the extra blanket 0.20mm outer-pad rule, not a new fab requirement.
Ignores trace/via obstacles, so nonempty regions are only potential placements.
"""
from pathlib import Path
import json,math
from shapely.geometry import Point,box
from shapely.ops import unary_union,nearest_points
from shapely.strtree import STRtree
G=Path(__file__).resolve().parent;R=G.parents[2];C=G/'emmc-escape-checked';c=json.load(open(C/'copper.json'));pd=json.load(open(R/'source/design/pads.json'));pads=pd['pads'];pg=[Point(p['x'],p['y']).buffer(p['w']/2,64) if p['shape']=='circle' else box(p['x']-p['w']/2,p['y']-p['h']/2,p['x']+p['w']/2,p['y']+p['h']/2) for p in pads];tree=STRtree(pg);rows=[]
for vi in sorted({r['via_index'] for r in json.load(open(C/'evaluation.json'))['remaining']}):
 if vi>=len(c['vias']):continue
 v=c['vias'][vi];p=Point(v['x'],v['y']);window=box(v['x']-1.6,v['y']-1.6,v['x']+1.6,v['y']+1.6).intersection(box(-3.1,-51.1,36.1,3.1));ids=tree.query(window.buffer(.3));own=[j for j in ids if pads[j]['net']==v['net'] and pg[j].distance(p)<=v['d']/2+1e-6];foreign=[pg[j].buffer(v['hole']/2+.2001,32) for j in ids if pads[j]['net']!=v['net']];free=window.difference(unary_union(foreign)).buffer(0);exact=free;robust=free
 for j in own:exact=exact.intersection(pg[j].buffer(v['d']/2,32));robust=robust.intersection(pg[j].buffer(v['d']/2-.005,32))
 row=dict(via_index=vi,net=v['net'],old=[v['x'],v['y']],own_pad_contacts=[pads[j]['ref']+'.'+pads[j]['names'][0] for j in own],fixed_pad_free_area_mm2=free.area,can_retain_pad_contact=not exact.is_empty,can_retain_5um_overlap=not robust.is_empty)
 if not exact.is_empty:
  a,b=nearest_points(p,exact);row['nearest_pad_legal_point']=[b.x,b.y];row['minimum_displacement_mm']=a.distance(b)
 else:row['required_action']='add/reroute a pad connection or move a component; a coordinate-only nudge cannot retain this contact'
 rows.append(row)
(G/'fixed-pad-regions.json').write_text(json.dumps(dict(scope='Strict extra outer-pad constraint. Fixed-pad geometry only; foreign traces, drills, return paths and SI still require checks.',results=rows),indent=2)+'\n');print('Contact cannot be retained under strict rule:',[(r['via_index'],r['net'],r['own_pad_contacts']) for r in rows if not r['can_retain_pad_contact']])
