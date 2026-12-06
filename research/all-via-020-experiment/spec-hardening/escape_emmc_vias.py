"""Discrete local via moves out of NC-pad pockets that continuous shoves cannot leave.
Experimental seed only. All attached endpoints follow; independent DRC must pass.
"""
from pathlib import Path
import json,math
G=Path(__file__).resolve().parent;c=json.load(open(G/'strict-refined-copper.json'));changes=[]
for net,old,new in [('EMMC_RSTN',(22.6,-4.1),(22.0,-4.1)),('EMMC_D6',(22.6,-4.6),(21.9,-5.3))]:
 v=min((v for v in c['vias'] if v['net']==net),key=lambda v:math.dist((v['x'],v['y']),old));pos=(v['x'],v['y']);assert math.dist(pos,old)<.05
 v.update(x=new[0],y=new[1])
 for t in c['traces']:
  if t['net']!=net:continue
  for i,q in enumerate(t['pts']):
   if math.dist((q['x'],q['y']),pos)<1e-6:t['pts'][i]=dict(x=new[0],y=new[1])
 changes.append(dict(net=net,old=pos,new=new,reason='leave four-NC-pad pocket, fixed lands stay unchanged'))
(G/'emmc-escape-seed.json').write_text(json.dumps(c)+'\n');(G/'emmc-escape-changes.json').write_text(json.dumps(changes,indent=2)+'\n');print(changes)
