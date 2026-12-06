"""Find discrete local via placements outside fixed-pad pockets.
Preserve all existing via-to-component-pad contacts, widths/layers/pads.
Only accept a seed with no new substantial basic-copper overlap on affected legs.
Strict independent DRC, continuity and SI checks are still required afterward.
"""
from pathlib import Path
import json,math,sys,os
from collections import defaultdict
import numpy as np
from shapely.geometry import Point,LineString,box,Polygon
from shapely.strtree import STRtree
G=Path(__file__).resolve().parent;R=G.parents[2];source=Path(sys.argv[1]);dest=Path(sys.argv[2]);case=source.parent;c=json.load(open(source));sys.path.insert(0,str(G.parent));from geometry_inputs import load_pads
pd=load_pads(R,c);pads=pd['pads'];rows=json.load(open(case/'evaluation.json'))['remaining'];limit=int(sys.argv[3]) if len(sys.argv)>3 else 14
max_cu=float(os.environ.get('SEED_MAX_COPPER_DEFICIT','.001'));max_hole=float(os.environ.get('SEED_MAX_HOLE_DEFICIT','.09'));
rad=float(os.environ.get('SEARCH_RADIUS','.8'));padstubs=bool(os.environ.get('PAD_STUBS'));only={int(x) for x in os.environ.get('VIA_IDS','').split(',') if x}
pg=[Point(p['x'],p['y']).buffer(p['w']/2,32) if p['shape']=='circle' else box(p['x']-p['w']/2,p['y']-p['h']/2,p['x']+p['w']/2,p['y']+p['h']/2) for p in pads];pt=STRtree(pg)
allv=c['vias']+[dict(v,net='GND') for v in pd['footprintVias']];seen=set();records=[]
for row in sorted(rows,key=lambda r:r['gap_mm']):
 vi=row['via_index']
 if vi in seen or vi>=len(c['vias']) or (only and vi not in only):continue
 seen.add(vi);v=c['vias'][vi];net=v['net'];old=np.array([v['x'],v['y']]);op=Point(old);own=[j for j in pt.query(op.buffer(v['d']/2+.001)) if pads[j]['net']==net and pg[j].distance(op)<=v['d']/2+1e-6]
 tg=[LineString([(p['x'],p['y']) for p in t['pts']]) for t in c['traces']];tt=STRtree(tg);vp=[Point(w['x'],w['y']) for w in allv];vt=STRtree(vp);adj=[]
 for ti,t in enumerate(c['traces']):
  if t['net']!=net:continue
  for k,q in enumerate(t['pts']):
   if math.dist((q['x'],q['y']),old)<1e-6:
    if k>0:adj.append((ti,k-1))
    if k<len(t['pts'])-1:adj.append((ti,k))
 # Fixed geometry is what creates disconnected feasible pockets. First find
 # pad-clear candidate islands, then score the required local copper motion.
 candidates=[]
 for dx in np.arange(-rad,rad+.001,.025):
  for dy in np.arange(-rad,rad+.001,.025):
   d=math.hypot(dx,dy)
   if d<.02 or d>rad+.05:continue
   q=old+[dx,dy];p=Point(q)
   if not(-3.1<q[0]<36.1 and -51.1<q[1]<3.1):continue
   if any(math.dist(q,h)<1.725 for h in [(0,0),(33,0),(0,-48),(33,-48)]):continue
   if not padstubs and any(pg[j].distance(p)>v['d']/2-.005 for j in own):continue
   if any(pads[j]['net']!=net and pg[j].distance(p)<v['hole']/2+.2005 for j in pt.query(p.buffer(v['hole']/2+.201))):continue
   candidates.append((d,q))
 candidates.sort(key=lambda x:x[0]);best=None
 # Include directional diversity rather than spending every trial next to one wall.
 bins=defaultdict(list)
 for d,q in candidates:bins[int((math.atan2(*(q-old)[::-1])+math.pi)*16/(2*math.pi))%16].append((d,q))
 trials=[]
 for rr in range(12):
  for b in bins.values():
   if len(b)>rr:trials.append(b[rr])
 for d,q in trials:
  p=Point(q);deficit=0.;maxcu=0.
  for j in vt.query(p.buffer(.6)):
   if j==vi:continue
   w=allv[j];dist=p.distance(vp[j]);req=.2005+(v['hole']+w['hole'])/2 if w['net']==net else .2005+max((v['hole']+w['d'])/2,(w['hole']+v['d'])/2)
   deficit+=max(0,req-dist)
   if w['net']!=net:maxcu=max(maxcu,(v['d']+w['d'])/2+.1-dist)
  for j in tt.query(p.buffer(1.1)):
   t=c['traces'][j]
   if t['net']==net:continue
   dist=p.distance(tg[j]);deficit+=max(0,v['hole']/2+.2005+t['w']/2-dist);maxcu=max(maxcu,v['d']/2+.1+t['w']/2-dist)
  legs=[]
  for ti,k in adj:
   t=c['traces'][ti];ends=[np.array([a['x'],a['y']]) for a in t['pts'][k:k+2]];ends=[q if np.linalg.norm(a-old)<1e-6 else a for a in ends];line=LineString(ends);legs.append((t,line))
  if padstubs:
   for j in own:
    if pg[j].distance(p)>v['d']/2-.005:
     legs.append((dict(net=net,layer=pads[j]['layer'],w=.1),LineString([q,(pads[j]['x'],pads[j]['y'])])))
  for t,line in legs:
   for j in tt.query(line.buffer(t['w']/2+1.1)):
    u=c['traces'][j]
    if u['net']==net or u['layer']!=t['layer']:continue
    maxcu=max(maxcu,(t['w']+u['w'])/2+.1-line.distance(tg[j]))
   for j in pt.query(line.buffer(t['w']/2+.101)):
    u=pads[j]
    if u['net']!=net and u['layer']==t['layer']:maxcu=max(maxcu,t['w']/2+.1-line.distance(pg[j]))
   for j in vt.query(line.buffer(.5)):
    w=allv[j]
    if w['net']==net:continue
    dist=line.distance(vp[j]);maxcu=max(maxcu,w['d']/2+t['w']/2+.1-dist);deficit+=max(0,w['hole']/2+.2005+t['w']/2-dist)
  if maxcu>max_cu:continue
  score=deficit+10*max(0,maxcu)+.002*d
  if best is None or score<best[0]:best=(score,q,d,deficit,maxcu)
 if best is None:
  records.append(dict(via_index=vi,net=net,status='no safe direct jump',pad_clear_candidates=len(candidates),own_contacts=len(own)));print(records[-1],flush=True);continue
 score,q,d,deficit,maxcu=best
 # Large unresolved hole deficits need a local reroute rather than another shove.
 if deficit>max_hole:
  records.append(dict(via_index=vi,net=net,status='direct jump needs reroute',best_deficit_mm=deficit));print(records[-1],flush=True);continue
 v.update(x=float(q[0]),y=float(q[1]))
 if padstubs:
  for j in own:
   if pg[j].distance(Point(q))>v['d']/2-.005:
    c['traces'].append(dict(net=net,layer=pads[j]['layer'],w=.1,pts=[dict(x=v['x'],y=v['y']),dict(x=pads[j]['x'],y=pads[j]['y'])],_si_fix='explicit pad connection after discrete via escape'))
 for t in c['traces']:
  if t['net']!=net:continue
  for k,p in enumerate(t['pts']):
   if math.dist((p['x'],p['y']),old)<1e-6:t['pts'][k]=dict(x=v['x'],y=v['y'])
 records.append(dict(via_index=vi,net=net,status='moved seed',old=old.tolist(),new=q.tolist(),distance_mm=d,hole_deficit_mm=deficit,max_basic_copper_deficit_mm=maxcu));print(records[-1],flush=True)
 if sum(r['status']=='moved seed' for r in records)>=limit:break
(dest.with_suffix('.changes.json')).write_text(json.dumps(records,indent=2)+'\n');dest.write_text(json.dumps(c)+'\n')
