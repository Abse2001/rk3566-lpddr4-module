from pathlib import Path
import json,math,os
import numpy as np,shapely
from shapely.geometry import Point,LineString,box
from shapely.ops import unary_union
G=Path(__file__).resolve().parent;R=G.parents[2];c=json.load(open(os.environ.get('SOURCE_COPPER',str(G/'emmc-escape-checked/copper.json'))));p=json.load(open(R/'source/design/pads.json'));oldi=next(i for i,v in enumerate(c['vias']) if v.get('_orig_via_index')==686);old=c['vias'][oldi];x,y=old['x'],old['y'];win=box(x-2,y-2,min(x+2,36.1),y+2);obs=[]
for q in p['pads']:
 if q['net']=='GND':continue
 g=Point(q['x'],q['y']).buffer(q['w']/2,32) if q['shape']=='circle' else box(q['x']-q['w']/2,q['y']-q['h']/2,q['x']+q['w']/2,q['y']+q['h']/2)
 if g.distance(win)<.3:obs.append(g.buffer(.2755,32))
for t in c['traces']:
 if t['net']=='GND':continue
 g=LineString([(v['x'],v['y']) for v in t['pts']])
 if g.distance(win)<.2755+t['w']/2:obs.append(g.buffer(.2755+t['w']/2,16))
for i,v in enumerate(c['vias']+[dict(v,net='GND') for v in p['footprintVias']]):
 if i==oldi:continue
 r=.2005+(.15+v['hole'])/2 if v['net']=='GND' else .2005+max((.15+v['d'])/2,(v['hole']+.25)/2)
 if Point(v['x'],v['y']).distance(win)<r:obs.append(Point(v['x'],v['y']).buffer(r,32))
xs=np.arange(x-2,min(x+2,36.1),.01);ys=np.arange(y-2,y+2,.01);X,Y=np.meshgrid(xs,ys);free=~shapely.contains_xy(unary_union(obs),X,Y);sites=[]
for yy,xx in zip(Y[free],X[free]):
 if math.dist((xx,yy),(x,y))>2:continue
 # Prefer short total connections to both the ESD ground and the connector ground.
 cost=math.dist((xx,yy),(35.25,-33.81))+math.dist((xx,yy),(34.815,-33.5));sites.append((cost,float(xx),float(yy)))
sites.sort();selected=[]
for s in sites:
 if all(math.dist(s[1:],t[1:])>.15 for t in selected):selected.append(s)
 if len(selected)==10:break
(G/'ground-escape-sites.json').write_text(json.dumps(dict(old=old,sites=selected,point_clearance_scope='strict pads, all foreign traces and drilled vias; planes must be re-clipped; connections still need routing'),indent=2)+'\n');print(selected)
