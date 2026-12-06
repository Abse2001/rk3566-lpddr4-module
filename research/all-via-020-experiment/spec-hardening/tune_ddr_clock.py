"""Try equal local delay additions to DDR channel-A clock for material margin.
No mask changes; refuse unequal additions. Independent geometry and timing follow.
"""
from pathlib import Path
import json,os,runpy,math
E=Path(__file__).resolve().parents[1];G=E/'spec-hardening';c=json.load(open(G/'checked/copper.json'));names=['DDR_CK_t_a','DDR_CK_c_a'];cp=G/'ddr-clock-copper.json';rp=G/'ddr-clock-routes.json';cp.write_text(json.dumps(c));rp.write_text(json.dumps(dict(nets={n:dict(segs=[t for t in c['traces'] if t['net']==n],vias=[v for v in c['vias'] if v['net']==n]) for n in names})))
os.environ.update(COPPER=str(cp),ROUTES=str(rp),DELAY='1',HOLE_RULE='1',MIN_L='.25',AMPS='.3,.2,.1,.05')
g=runpy.run_path(str(E/'tune_pairs_experiment.py'));need=3/g['_tm']['outer_0.11'];done=[]
for n,mate in zip(names,reversed(names)):done.append(g['lengthen'](n,need,mate))
print('Wanted equivalent mm',need,'added',done,flush=True)
assert min(done)>need-.05 and max(done)-min(done)<.03,('could not add balanced clock delay',done)
# Preserve exact endpoint/via attachment keys after the tuner's four-place output.
for t in g['cu']['traces']:
 if t['net'] not in names:continue
 for i in [0,-1]:
  q=t['pts'][i]
  for v in g['cu']['vias']:
   if v['net']==t['net'] and math.dist((q['x'],q['y']),(v['x'],v['y']))<.00006:t['pts'][i]=dict(x=v['x'],y=v['y'])
cp.write_text(json.dumps(g['cu'])+'\n');(G/'ddr-clock-change.json').write_text(json.dumps(dict(target_added_ps=3,added_equivalent_mm=done),indent=2)+'\n')
