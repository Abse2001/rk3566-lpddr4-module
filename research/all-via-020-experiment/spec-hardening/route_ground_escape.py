"""Try two local ground connections after moving the trapped connector drill.
Existing signal routes/pads stay frozen in this attempt. Not an accepted board.
"""
from pathlib import Path
import json,os,subprocess,sys
G=Path(__file__).resolve().parent;E=G.parent;R=E.parents[1];P=G/os.environ.get('ROUTE_CASE','ground-route');P.mkdir(exist_ok=True);c=json.load(open(os.environ.get('SOURCE_COPPER',str(G/'discrete-combined-seed.json'))));pd=json.load(open(R/'source/design/pads.json'));v=next(v for v in c['vias'] if v.get('_orig_via_index')==686);old=(v['x'],v['y']);site=json.load(open(G/'ground-escape-sites.json'))['sites'][0];new=(site[1],site[2]);v.update(x=new[0],y=new[1]);removed=[]
for t in c['traces']:
 if t['net']=='GND' and any(((p['x']-old[0])**2+(p['y']-old[1])**2)<1e-12 for p in t['pts']):removed.append(t)
assert len(removed)==1 and removed[0]['layer']=='top';c['traces']=[t for t in c['traces'] if t not in removed];cp=P/'copper.json';cp.write_text(json.dumps(c)+'\n')
for layer,start in [('top',(35.25,-33.81)),('bottom',(34.815,-33.5))]:
 pp=dict(pd);pp['pads']=pd['pads']+[dict(ref=ref,names=['anchor'],net='GND',layer=layer,shape='circle',w=.08,h=.08,x=xy[0],y=xy[1]) for ref,xy in [('LOCAL_START',start),('LOCAL_END',new)]];padfile=P/f'{layer}-pads.json';padfile.write_text(json.dumps(pp));rp=P/f'{layer}-routes.json';rp.write_text(json.dumps(dict(nets={'GND':dict(segs=[],vias=[])})))
 env=dict(os.environ,ROUTES=str(rp.resolve()),COPPER=str(cp.resolve()),LOCAL_PADS=str(padfile.resolve()),LOCAL_TERMINALS='LOCAL_START,LOCAL_END',NETS='GND',LAYERS=layer,HOLE_RULE='1',LOCAL_GRID='.01',W='.1',NECK_W='.1',M='.0005',MARGIN_BOX='1.5')
 with (P/f'{layer}-route.log').open('w') as log:subprocess.run([sys.executable,str(E/'reroute_cec_section.py')],env=env,stdout=log,stderr=subprocess.STDOUT,check=True)
 rt=json.load(open(rp));assert rt['nets']['GND']['segs'],(layer,'no legal local route')
 print(layer,'routed',flush=True)
(P/'change.json').write_text(json.dumps(dict(via_original_index=686,old=old,new=new,removed_top_trace=removed[0],note='Local GND route experiment; return-path inductance is not qualified by connectivity.'),indent=2)+'\n')
