"""Experimentally reroute only the tails at one selected through-via.
Foreign nets, widths, component pads and the remaining same-net tree stay fixed.
No candidate is accepted before independent geometry/connectivity/SI checks.
"""
from pathlib import Path
import json,os,math,sys,subprocess
G=Path(__file__).resolve().parent;R=G.parents[2];vi=int(os.environ['ORIGINAL_VIA']);trim=int(os.environ.get('TRIM_POINTS','4'));case=os.environ.get('ROUTE_CASE',f'via-transition-{vi}');P=G/case;P.mkdir(exist_ok=True);c=json.load(open(os.environ.get('SOURCE_COPPER',str(G/'ground-contact-checked/copper.json'))));pd=json.load(open(R/'source/design/pads.json'));v=next(v for v in c['vias'] if v.get('_orig_via_index')==vi);old=(v['x'],v['y']);net=v['net'];terms=[];removed=[];newtr=[];widths=set()
for t in c['traces']:
 if t['net']!=net:newtr.append(t);continue
 ends=[k for k in (0,len(t['pts'])-1) if math.dist((t['pts'][k]['x'],t['pts'][k]['y']),old)<1e-6]
 if not ends:newtr.append(t);continue
 assert len(ends)==1;assert len(t['pts'])>trim+1,'tail trim would remove the entire trace';side=ends[0];q=json.loads(json.dumps(t));removed.append(json.loads(json.dumps(t)));widths.add(t['w']);q['pts']=q['pts'][trim:] if side==0 else q['pts'][:-trim];anchor=q['pts'][0 if side==0 else -1];terms.append((q['layer'],anchor));newtr.append(q)
assert len(terms)==2 and len({l for l,p in terms})==2 and len(widths)==1,(terms,widths)
# Removing tails must not discard another via or component-pad attachment.
from shapely.geometry import Point,LineString,box
for oldt in removed:
 newt=next(t for t in newtr if t.get('_orig_trace_index')==oldt.get('_orig_trace_index'))
 oldline=LineString([(p['x'],p['y']) for p in oldt['pts']]);newline=LineString([(p['x'],p['y']) for p in newt['pts']]);w=oldt['w']
 for p in pd['pads']:
  if p['layer']!=oldt['layer'] or p['net']!=net:continue
  shape=Point(p['x'],p['y']).buffer(p['w']/2,64) if p['shape']=='circle' else box(p['x']-p['w']/2,p['y']-p['h']/2,p['x']+p['w']/2,p['y']+p['h']/2)
  assert oldline.distance(shape)>w/2+1e-6 or newline.distance(shape)<=w/2+1e-6,('tail holds a pad contact',p)
 for q in c['vias']:
  if q is v or q['net']!=net:continue
  point=Point(q['x'],q['y']);assert oldline.distance(point)>w/2+q['d']/2+1e-6 or newline.distance(point)<=w/2+q['d']/2+1e-6,('tail holds another via contact',q)
c['traces']=newtr;c['vias'].remove(v);cp=P/'copper.json';cp.write_text(json.dumps(c));rp=P/'routes.json';rp.write_text(json.dumps(dict(nets={net:dict(segs=[],vias=[])})));pp=dict(pd);pp['pads']=pd['pads']+[dict(ref=f'LOCAL_{i}',names=['anchor'],net=net,shape='circle',w=.08,h=.08,layer=l,**p) for i,(l,p) in enumerate(terms)];pf=P/'pads.json';pf.write_text(json.dumps(pp));width=str(next(iter(widths)))
env=dict(os.environ,ROUTES=str(rp.resolve()),COPPER=str(cp.resolve()),LOCAL_PADS=str(pf.resolve()),LOCAL_TERMINALS='LOCAL_0,LOCAL_1',NETS=net,LAYERS=os.environ.get('LAYERS_OVERRIDE',','.join(l for l,p in terms)),HOLE_RULE='1',LOCAL_GRID=os.environ.get('LOCAL_GRID','.01'),W=width,NECK_W=width,M='.0005',MARGIN_BOX=os.environ.get('MARGIN_BOX','2'),VIA_TARGET=os.environ.get('VIA_TARGET_OVERRIDE','1'),VIA_COST='2')
with (P/'route.log').open('w') as f:subprocess.run([sys.executable,str(G/'reroute_local_transition.py')],env=env,stdout=f,stderr=subprocess.STDOUT,check=True)
rt=json.load(open(rp))['nets'][net];assert len(rt['vias'])==int(env['VIA_TARGET']) and rt['segs'],'no complete requested-via local route';cc=json.load(open(cp));nv=min(rt['vias'],key=lambda q:math.dist((q['x'],q['y']),old));found=[q for q in cc['vias'] if q['net']==net and math.dist((q['x'],q['y']),(nv['x'],nv['y']))<1e-6];assert len(found)==1;found[0]['_orig_via_index']=vi;cp.write_text(json.dumps(cc)+'\n');(P/'change.json').write_text(json.dumps(dict(net=net,old_via=v,new_via=found[0],terminals=terms,removed_sections=removed,trim_points=trim),indent=2)+'\n');print('ROUTED',case,net,nv,flush=True)
