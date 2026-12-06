"""Restore sub-micron offsets to the centres of narrow PMIC lands.
The previous optimizer's 0.2005 mm desired margin is impossible between both
adjacent lands at this pitch. This changes only coordinates, never gate limits.
Independent DRC still uses its original 0.20 mm rule and 0.0001 mm tolerance.
"""
from pathlib import Path
import json,math,sys
G=Path(__file__).resolve().parent;R=G.parents[2];c=json.load(open(Path(sys.argv[1]) if len(sys.argv)>1 else G/'strict-csi-polish-copper.json'));sys.path.insert(0,str(G.parent));from geometry_inputs import load_pads
pads=load_pads(R,c)['pads'];records=[]
for i,v in enumerate(c['vias']):
 candidates=[p for p in pads if p['ref']=='U3' and p['net']==v['net'] and abs(v['x']-p['x'])<=p['w']/2 and abs(v['y']-p['y'])<=p['h']/2]
 if len(candidates)!=1:continue
 p=candidates[0];axis='x' if p['w']<p['h'] else 'y'
 if min(p['w'],p['h'])>.16 or abs(v[axis]-p[axis])>.002 or abs(v[axis]-p[axis])<1e-9:continue
 old=dict(v);v[axis]=p[axis]
 for t in c['traces']:
  if t['net']!=v['net']:continue
  for q in t['pts']:
   if math.dist((q['x'],q['y']),(old['x'],old['y']))<1e-6:q['x']=v['x'];q['y']=v['y']
 records.append(dict(via_index=i,original_index=v.get('_orig_via_index'),net=v['net'],pad=p['names'][0],axis=axis,old=old[axis],new=v[axis],displacement_mm=abs(old[axis]-v[axis])))
output=Path(sys.argv[2]) if len(sys.argv)>2 else G/'pmic-centered-copper.json'
output.write_text(json.dumps(c)+'\n');output.with_suffix('.changes.json').write_text(json.dumps(dict(note='Coordinate edits only. Acceptance thresholds untouched.',changes=records),indent=2)+'\n');print('Centered',len(records),'vias; largest movement',max(r['displacement_mm'] for r in records),'mm');print(records)
