import os as _os
HERE = _os.path.dirname(_os.path.abspath(__file__)); FS = _os.path.dirname(HERE)
RES = _os.path.join(HERE, 'results'); _os.makedirs(RES, exist_ok=True)
import sys, os, json
sys.argv=['run_all.py','g5v0147']; sys.path.insert(0, FS); os.chdir(FS)
import run_all, engine
run_all.init()
R=json.load(open('results/g5v0147.json'))['results']
worst={}
for r in R:
    if 'error' in r: continue
    if r['iface'] not in worst or r['mask_margin_mV']<worst[r['iface']]['mask_margin_mV']: worst[r['iface']]=r
out=[]
for iface,r in worst.items():
    j=[j for j in run_all.JOBS if j['iface']==iface and j['label']==r['label'] and j['corner']==r['corner']][0]
    engine.SOLVER='spice'
    a=engine.run_link(run_all.CU,run_all.PADS,j['legs'],j['io'],j['rate'],j['mask'],run_all.XT,j['carrier'],j['extra'],j['taps'])
    out.append(dict(iface=iface,label=r['label'],corner=r['corner'],fd=round(r['mask_margin_mV'],1),ngspice=round(a['mask_margin_mV'],1),pass_fd=r['pass_'],pass_spice=a['pass_']))
    print(out[-1],flush=True)
json.dump(out,open(_os.path.join(RES, 'ngspice-worst-cases.json'),'w'),indent=1)
