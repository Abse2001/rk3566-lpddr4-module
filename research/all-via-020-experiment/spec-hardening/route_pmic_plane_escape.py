"""Local PMIC via-in-pad escape trial. All foreign nets and component lands stay fixed.
Only a via with no attached trace vertices may use this adapter: it reconnects
its top land by a width-preserving declared power stub and re-clips planes later.
Passing geometry alone does not qualify power-current or transient performance.
"""
from pathlib import Path
import json,os,math,sys,subprocess
import numpy as np,shapely
from shapely.geometry import Point,LineString,box,Polygon
from shapely.ops import unary_union
G=Path(__file__).resolve().parent;E=G.parent;R=G.parents[2];P=G/os.environ.get('ROUTE_CASE','pmic-plane-escape');P.mkdir(exist_ok=True)
c=json.load(open(G/'ground-contact-checked/copper.json'));pd=json.load(open(R/'source/design/pads.json'));vi=559;v=c['vias'][vi];net=v['net'];old=(v['x'],v['y']);assert net=='VCC_DDR'
assert not any(t['net']==net and any(math.dist((p['x'],p['y']),old)<1e-6 for p in t['pts']) for t in c['traces'])
def padshape(p):return Point(p['x'],p['y']).buffer(p['w']/2,64) if p['shape']=='circle' else box(p['x']-p['w']/2,p['y']-p['h']/2,p['x']+p['w']/2,p['y']+p['h']/2)
own=[p for p in pd['pads'] if p['net']==net and padshape(p).distance(Point(old))<v['d']/2+1e-6];assert len(own)==1 and own[0]['layer']=='top';pad=own[0];obs=[];rad=2.;win=Point(old).buffer(rad+.4)
for p in pd['pads']:
 if p['net']!=net:
  g=padshape(p)
  if g.intersects(win):obs.append(g.buffer(v['hole']/2+.201,32))
for t in c['traces']:
 if t['net']!=net:
  g=LineString([(p['x'],p['y']) for p in t['pts']])
  if g.intersects(win):obs.append(g.buffer(t['w']/2+v['hole']/2+.201,32))
for j,w in enumerate(c['vias']+[dict(w,net='GND') for w in pd['footprintVias']]):
 if j==vi:continue
 r=.201+(v['hole']+w['hole'])/2 if w['net']==net else .201+max((v['hole']+w['d'])/2,(v['d']+w['hole'])/2)
 if Point(w['x'],w['y']).intersects(win):obs.append(Point(w['x'],w['y']).buffer(r,32))
for pl in c.get('_extra_pours',[]):
 if pl['net']!=net:obs.append(Polygon([(p['x'],p['y']) for p in pl['outer']]).buffer(v['hole']/2+.201,32))
xs=np.arange(old[0]-rad,old[0]+rad,.01);ys=np.arange(old[1]-rad,old[1]+rad,.01);X,Y=np.meshgrid(xs,ys);free=~shapely.contains_xy(unary_union(obs),X,Y);sites=[]
for y,x in zip(Y[free],X[free]):
 d=math.dist(old,(x,y))
 if d<=rad:sites.append((d,float(x),float(y)))
sites.sort();selected=[]
for s in sites:
 if all(math.dist(s[1:],q[1:])>.12 for q in selected):selected.append(s)
 if len(selected)>=15:break
(P/'sites.json').write_text(json.dumps(dict(via=v,sites=selected,top_land=pad),indent=2)+'\n')
print('legal drill candidates',len(selected),selected[:4],flush=True)
for i,(_,x,y) in enumerate(selected):
 trial=json.loads(json.dumps(c));trial['vias'][vi].update(x=x,y=y);cp=P/f'copper-{i}.json';cp.write_text(json.dumps(trial));pp=dict(pd);pp['pads']=pd['pads']+[dict(ref='LOCAL_END',names=['anchor'],net=net,layer='top',shape='circle',w=.08,h=.08,x=x,y=y),dict(pad,ref='LOCAL_START')];pf=P/f'pads-{i}.json';pf.write_text(json.dumps(pp));rp=P/f'routes-{i}.json';rp.write_text(json.dumps(dict(nets={net:dict(segs=[],vias=[])})))
 env=dict(os.environ,COPPER=str(cp.resolve()),ROUTES=str(rp.resolve()),LOCAL_PADS=str(pf.resolve()),LOCAL_TERMINALS='LOCAL_START,LOCAL_END',NETS=net,LAYERS='top',W=os.environ.get('STUB_WIDTH','.25'),NECK_W=os.environ.get('STUB_WIDTH','.25'),LOCAL_GRID='.01',M='.0005',HOLE_RULE='1',MARGIN_BOX='1.0')
 with (P/f'route-{i}.log').open('w') as f:subprocess.run([sys.executable,str(E/'reroute_cec_section.py')],env=env,stdout=f,stderr=subprocess.STDOUT,check=True)
 rt=json.load(open(rp))['nets'][net]
 if rt['segs'] and not rt['vias']:
  (P/'copper.json').write_text(cp.read_text());(P/'change.json').write_text(json.dumps(dict(via_index=vi,old=old,new=[x,y],segs=rt['segs'],stub_width_mm=float(os.environ.get('STUB_WIDTH','.25')),classification='Local experiment; power-current checks still required'),indent=2)+'\n');print('ROUTED site',i,x,y,flush=True);break
 print('no route to site',i,flush=True)
else:raise RuntimeError('No legal top stub found to any tested all-layer via position')
