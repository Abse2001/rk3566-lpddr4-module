"""Remove the obsolete end tail when the relocated via already lies on its route.
Only the selected serial MIPI terminal is changed; no other pad/via may be lost.
"""
from pathlib import Path
import json,math
from shapely.geometry import Point,LineString
G=Path(__file__).resolve().parent;c=json.load(open(G/'contact-safe-checked/copper.json'));v=next(v for v in c['vias'] if v.get('_orig_via_index')==715);vp=Point(v['x'],v['y']);changed=[]
for t in c['traces']:
 if t['net']!=v['net'] or t['layer']!='top' or math.dist((t['pts'][-1]['x'],t['pts'][-1]['y']),(v['x'],v['y']))>1e-6:continue
 old=t['pts'];best=None
 for i,(a,b) in enumerate(zip(old[:-2],old[1:-1])):
  line=LineString([(a['x'],a['y']),(b['x'],b['y'])])
  if line.distance(vp)>.002:continue
  tail=LineString([(q['x'],q['y']) for q in old[i+1:]])
  if tail.length<.3:continue
  assert not any(w['net']==v['net'] and w is not v and tail.distance(Point(w['x'],w['y']))<w['d']/2+.05 for w in c['vias']),'tail touches another required via'
  best=i;break
 assert best is not None,'via not on an earlier serial segment'
 t['pts']=old[:best+1]+[dict(x=v['x'],y=v['y'])];t['_via_escape_trim']=True;changed.append(dict(net=t['net'],layer=t['layer'],old_length_mm=LineString([(p['x'],p['y']) for p in old]).length,new_length_mm=LineString([(p['x'],p['y']) for p in t['pts']]).length,removed_vertices=len(old)-len(t['pts'])))
assert len(changed)==1
(G/'trimmed-copper.json').write_text(json.dumps(c)+'\n');(G/'trimmed-changes.json').write_text(json.dumps(changed,indent=2)+'\n');print(changed)
