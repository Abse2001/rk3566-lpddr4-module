"""Remove a redundant trapped PMIC_SLEEP transition; bridge to the next existing via.
Only that net's obsolete top section and inner3 tail are replaced. No new drills.
"""
from pathlib import Path
import json,os,math,subprocess,sys
from shapely.geometry import Point,LineString,box
G=Path(__file__).resolve().parent;E=G.parent;R=G.parents[2];P=G/'sleep-bridge';P.mkdir(exist_ok=True);c=json.load(open(G/'ground-contact-checked/copper.json'));pd=json.load(open(R/'source/design/pads.json'));v=next(v for v in c['vias'] if v.get('_orig_via_index')==1157);old=(v['x'],v['y']);net=v['net'];top=next(t for t in c['traces'] if t['net']==net and t['layer']=='top' and math.dist((t['pts'][0]['x'],t['pts'][0]['y']),old)<1e-6);dest=top['pts'][-1];end=next(w for w in c['vias'] if w['net']==net and math.dist((w['x'],w['y']),(dest['x'],dest['y']))<1e-6);line=LineString([(p['x'],p['y']) for p in top['pts']])
for p in pd['pads']:
 if p['net']!=net or p['layer']!='top':continue
 sh=Point(p['x'],p['y']).buffer(p['w']/2,32) if p['shape']=='circle' else box(p['x']-p['w']/2,p['y']-p['h']/2,p['x']+p['w']/2,p['y']+p['h']/2)
 assert line.distance(sh)>.051,('removed section touches a required pad',p['ref'],p['names'])
start=None
for t in c['traces']:
 if t['net']==net and t['layer']=='inner3' and math.dist((t['pts'][-1]['x'],t['pts'][-1]['y']),old)<1e-6:t['pts']=t['pts'][:-2];start=t['pts'][-1]
assert start;c['traces'].remove(top);c['vias'].remove(v);cp=P/'copper.json';cp.write_text(json.dumps(c));rp=P/'routes.json';rp.write_text(json.dumps(dict(nets={net:dict(segs=[],vias=[])})));pp=dict(pd);pp['pads']=pd['pads']+[dict(ref=f'LOCAL_{i}',names=['anchor'],net=net,shape='circle',w=.08,h=.08,layer='inner3',**p) for i,p in enumerate([start,dest])];pf=P/'pads.json';pf.write_text(json.dumps(pp))
env=dict(os.environ,ROUTES=str(rp.resolve()),COPPER=str(cp.resolve()),LOCAL_PADS=str(pf.resolve()),LOCAL_TERMINALS='LOCAL_0,LOCAL_1',NETS=net,LAYERS='inner3',HOLE_RULE='1',LOCAL_GRID='.01',W='.1',NECK_W='.1',M='.0005',MARGIN_BOX='3')
with (P/'route.log').open('w') as f:subprocess.run([sys.executable,str(E/'reroute_cec_section.py')],env=env,stdout=f,stderr=subprocess.STDOUT,check=True)
rt=json.load(open(rp));assert rt['nets'][net]['segs'] and not rt['nets'][net]['vias'],'no legal local bridge';(P/'change.json').write_text(json.dumps(dict(net=net,removed_via=v,removed_top_section=top,source_anchor=start,destination_existing_via=end,note='One fewer drill; original pad contacts preserved.'),indent=2)+'\n');print('PMIC_SLEEP bridge complete, one fewer drill')
