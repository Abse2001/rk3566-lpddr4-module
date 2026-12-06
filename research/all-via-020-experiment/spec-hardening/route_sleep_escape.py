"""Reroute only the short top/inner3 transition trapped between Y1 lands."""
from pathlib import Path
import json,os,math,subprocess,sys
G=Path(__file__).resolve().parent;R=G.parents[2];P=G/'sleep-route';P.mkdir(exist_ok=True);c=json.load(open(G/'ground-contact-checked/copper.json'));pd=json.load(open(R/'source/design/pads.json'));v=next(v for v in c['vias'] if v.get('_orig_via_index')==1157);old=(v['x'],v['y']);net=v['net'];c['vias'].remove(v);terms=[];removed=[]
for t in c['traces']:
 if t['net']!=net:continue
 if math.dist((t['pts'][-1]['x'],t['pts'][-1]['y']),old)<1e-6:
  assert t['layer']=='inner3';removed.append(dict(t));t['pts']=t['pts'][:-2];terms.append((t['layer'],t['pts'][-1]))
 elif math.dist((t['pts'][0]['x'],t['pts'][0]['y']),old)<1e-6:
  assert t['layer']=='top';removed.append(dict(t));t['pts']=t['pts'][2:];terms.append((t['layer'],t['pts'][0]))
assert len(terms)==2;cp=P/'copper.json';cp.write_text(json.dumps(c));rp=P/'routes.json';rp.write_text(json.dumps(dict(nets={net:dict(segs=[],vias=[])})));pp=dict(pd);pp['pads']=pd['pads']+[dict(ref=f'LOCAL_{i}',names=['anchor'],net=net,shape='circle',w=.08,h=.08,layer=l,**p) for i,(l,p) in enumerate(terms)];pf=P/'pads.json';pf.write_text(json.dumps(pp))
env=dict(os.environ,ROUTES=str(rp.resolve()),COPPER=str(cp.resolve()),LOCAL_PADS=str(pf.resolve()),LOCAL_TERMINALS='LOCAL_0,LOCAL_1',NETS=net,LAYERS='top,inner3',HOLE_RULE='1',LOCAL_GRID='.01',W='.1',NECK_W='.1',M='.0005',MARGIN_BOX='2',VIA_TARGET='1',VIA_COST='2')
with (P/'route.log').open('w') as f:subprocess.run([sys.executable,str(G/'reroute_local_transition.py')],env=env,stdout=f,stderr=subprocess.STDOUT,check=True)
rt=json.load(open(rp));assert len(rt['nets'][net]['vias'])==1 and rt['nets'][net]['segs'],'no complete one-via local route';cc=json.load(open(cp));nv=rt['nets'][net]['vias'][0];found=[w for w in cc['vias'] if w['net']==net and math.dist((w['x'],w['y']),(nv['x'],nv['y']))<1e-6];assert len(found)==1;found[0]['_orig_via_index']=1157;cp.write_text(json.dumps(cc)+'\n');(P/'change.json').write_text(json.dumps(dict(net=net,old_via=v,new_via=found[0],terminals=terms,removed_sections=removed),indent=2)+'\n');print('PMIC_SLEEP local transition routed; no other net rerouted')
