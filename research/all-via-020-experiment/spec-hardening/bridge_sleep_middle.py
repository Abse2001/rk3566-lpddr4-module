"""Remove the PMIC_SLEEP via trapped between crystal lands using existing vias.
Only its middle two sections are replaced. No crystal or foreign-net movement.
The new local route seeks extra spacing from fast signals; independent checks
and actual fabrication readback are still required before accepting this trial.
"""
from pathlib import Path
import json,os,sys,math,subprocess
from shapely.geometry import Point,LineString,box
G=Path(__file__).resolve().parent;R=G.parents[2];sys.path.insert(0,str(G.parent));from geometry_inputs import load_pads
P=G/os.environ.get('ROUTE_CASE','sleep-middle-bottom');P.mkdir(exist_ok=True);C=G/'bga-passive-balanced-final';c=json.load(open(C/'copper.json'));pd=load_pads(R,c);net='PMIC_SLEEP';vs={v.get('_orig_via_index'):v for v in c['vias']};start,old,end=[vs[i] for i in [1156,1157,1158]]
def near(p,v):return math.dist((p['x'],p['y']),(v['x'],v['y']))<1e-6
removed=[t for t in c['traces'] if t['net']==net and any(near(p,old) for p in t['pts'])];assert len(removed)==2 and {t['layer'] for t in removed}=={'top','inner3'}
for t in removed:
 line=LineString([(p['x'],p['y']) for p in t['pts']])
 for p in pd['pads']:
  if p['net']!=net or p['layer']!=t['layer']:continue
  shape=Point(p['x'],p['y']).buffer(p['w']/2,64) if p['shape']=='circle' else box(p['x']-p['w']/2,p['y']-p['h']/2,p['x']+p['w']/2,p['y']+p['h']/2)
  assert line.distance(shape)>t['w']/2+1e-6,('removed section holds pad',p)
c['traces']=[t for t in c['traces'] if t not in removed];c['vias'].remove(old);layer=os.environ.get('ROUTE_LAYER','bottom');cp=P/'copper.json';cp.write_text(json.dumps(c));rp=P/'routes.json';rp.write_text(json.dumps(dict(nets={net:dict(segs=[],vias=[])})));pp=dict(pd);pp['pads']=pd['pads']+[dict(ref=f'LOCAL_{i}',names=['anchor'],net=net,layer=layer,shape='circle',w=.08,h=.08,x=v['x'],y=v['y']) for i,v in enumerate([start,end])];pf=P/'pads.json';pf.write_text(json.dumps(pp));env=dict(os.environ,COPPER=str(cp.resolve()),ROUTES=str(rp.resolve()),LOCAL_PADS=str(pf.resolve()),LOCAL_TERMINALS='LOCAL_0,LOCAL_1',NETS=net,LAYERS=layer,W='.1',NECK_W='.1',LOCAL_GRID='.02',M='.0005',MARGIN_BOX='2',HOLE_RULE='1',VIA_TARGET='0',ADJACENT_FAST_EXTRA=os.environ.get('ADJACENT_FAST_EXTRA','.15'))
with (P/'route.log').open('w') as f:subprocess.run([sys.executable,str(G/'reroute_local_transition.py')],env=env,stdout=f,stderr=subprocess.STDOUT,check=True)
rt=json.load(open(rp))['nets'][net];assert rt['segs'] and not rt['vias'],'no complete no-new-via bridge';(P/'change.json').write_text(json.dumps(dict(net=net,removed_via=old,removed_traces=removed,new_segments=rt['segs'],endpoints_existing_vias=[1156,1158],extra_clearance_to_fast_copper_mm=float(env['ADJACENT_FAST_EXTRA']),note='One fewer through-hole; geometry and control-signal timing still require checks.'),indent=2)+'\n');print('ROUTED PMIC_SLEEP bridge without crystal-footprint via')
