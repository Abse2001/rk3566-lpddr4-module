"""Prepare an isolated copy of the unchanged repository simulations for a candidate."""
from pathlib import Path
import json,sys,shutil,math,hashlib
from collections import Counter
from shapely.geometry import LineString
from geometry_inputs import load_pads
R=Path(__file__).resolve().parents[2];E=Path(__file__).resolve().parent
case=Path(sys.argv[1]).resolve();S=Path('/workspace/rk3566-clearance-sim');(S/'source/route').mkdir(parents=True,exist_ok=True);(S/'source/si').mkdir(exist_ok=True);(S/'source/si/out').mkdir(exist_ok=True);(S/'source/design').mkdir(exist_ok=True)
for directory in ['source/route','source/si']:
 for f in (R/directory).glob('*.py'):shutil.copy2(f,S/directory/f.name)
for f in (R/'source/design').glob('*.json'):shutil.copy2(f,S/'source/design'/f.name)
for name in ['ddr.input.json','fixed.json','via_cal.json','ddr_timing.json']:
 f=R/'source/route'/name
 if f.exists():shutil.copy2(f,S/'source/route'/name)
A=S/'research/hdmi-eco';IN=A/'si';OUT=A/'validation';IN.mkdir(parents=True,exist_ok=True);OUT.mkdir(exist_ok=True)
for f in (R/'research/hdmi-eco').glob('*.py'):shutil.copy2(f,A/f.name)
for name in ['baseline-copper.json','baseline-pads.json','updated-pads.json','upstream-ddr.lane.routed.json']:
 shutil.copy2(R/'research/hdmi-eco/si'/name,IN/name)
shutil.copy2(R/'research/hdmi-eco/validation/carrier-hdmi.json',OUT/'carrier-hdmi.json')
shutil.copy2(case/'copper.json',IN/'updated-copper.json');shutil.copy2(case/'planes.json',IN/'updated-planes.json')
base=json.loads((E/'copper-start.json').read_text());cu=json.loads((case/'copper.json').read_text());ordered=json.loads((R/'research/hdmi-eco/si/ddr-board-precision.json').read_text());used=set();maxerror=0
actual_pads=load_pads(R,cu)
(S/'source/design/pads.json').write_text(json.dumps(actual_pads)+'\n')
(IN/'updated-pads.json').write_text(json.dumps(actual_pads)+'\n')
current_traces={t.get('_orig_trace_index',i):t for i,t in enumerate(cu['traces'])};current_vias={v.get('_orig_via_index',i):v for i,v in enumerate(cu['vias'])}
# Preserve original route order, replacing each uniform-width/layer wire chunk by its actual edited copper.
for t in ordered['traces']:
 n='DDR_'+t['connection_name'];route=t['route'];new=[];i=0
 while i<len(route):
  p=route[i]
  if p['route_type']=='wire':
   j=i+1
   while j<len(route) and route[j]['route_type']=='wire' and route[j]['layer']==p['layer'] and abs(route[j].get('width',.11)-p.get('width',.11))<1e-6:j+=1
   group=route[i:j]
   if len(group)<2:new.extend(group);i=j;continue
   line=LineString([(q['x']+15.2,q['y']-19) for q in group]);options=[]
   for k,old in enumerate(base['traces']):
    if old['net']==n and old['layer']==p['layer'] and abs(old['w']-p.get('width',.11))<1e-6 and k not in used:
     g=LineString([(q['x'],q['y']) for q in old['pts']]);options.append((g.hausdorff_distance(line),k))
   assert options,(n,p,'no actual wire candidate');err,k=min(options);assert err<.015,(n,'wire chunk mismatch',err);maxerror=max(maxerror,err);used.add(k);q=current_traces[k];pts=q['pts'];old=base['traces'][k]['pts'];start=(group[0]['x']+15.2,group[0]['y']-19)
   if math.dist(start,(old[-1]['x'],old[-1]['y']))<math.dist(start,(old[0]['x'],old[0]['y'])):pts=list(reversed(pts))
   new.extend(dict(route_type='wire',layer=q['layer'],width=q['w'],x=v['x']-15.2,y=v['y']+19) for v in pts);i=j
  elif p['route_type']=='via':
   options=[(math.dist((p['x']+15.2,p['y']-19),(v['x'],v['y'])),k) for k,v in enumerate(base['vias']) if v['net']==n]
   err,k=min(options);assert err<.002,(n,'via correspondence',err);v=current_vias[k];new.append(dict(p,x=v['x']-15.2,y=v['y']+19));i+=1
  else:new.append(p);i+=1
 t['route']=new
expected={k for k,t in enumerate(base['traces']) if t['net'].startswith('DDR_')};assert used==expected,('unmapped DDR copper',expected-used)
(IN/'ddr-board-precision.json').write_text(json.dumps(ordered)+'\n');(S/'source/route/ddr.lane.routed.json').write_text(json.dumps(ordered)+'\n')
record={'candidate':str(case),'unchanged_native_scripts':{str(f.relative_to(R)):hashlib.sha256(f.read_bytes()).hexdigest() for folder in ['source/route','source/si'] for f in (R/folder).glob('*.py')},'mapped_ddr_trace_objects':len(used),'maximum_reference_chunk_match_error_mm':maxerror,'note':'Wire geometry replaced from actual candidate, same object topology; no generic I/O model or thresholds changed.'}
(case/'simulation-adapter.json').write_text(json.dumps(record,indent=2)+'\n');print('Isolated simulation inputs ready:',S,'mapped',len(used),'DDR wire chunks; max baseline correspondence error',maxerror)
