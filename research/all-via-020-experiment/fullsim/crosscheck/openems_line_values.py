import os as _os
HERE = _os.path.dirname(_os.path.abspath(__file__)); FS = _os.path.dirname(HERE)
RES = _os.path.join(HERE, 'results'); _os.makedirs(RES, exist_ok=True)
import sys, os, json
sys.argv=['run_all.py','g5v0147']; sys.path.insert(0, FS); os.chdir(FS)
import run_all, engine, field2d
run_all.init()
R=json.load(open('results/g5v0147.json'))['results']
worst={}
for r in R:
    if 'error' in r: continue
    if r['iface'] not in worst or r['mask_margin_mV']<worst[r['iface']]['mask_margin_mV']: worst[r['iface']]=r
_s, _p = field2d.single, field2d.pair
SC={'outer':(68.81/76.71, 6.118/5.685), 'inner':(59.29/61.36, 7.231/6.836)}
def k(layer): return SC['outer'] if layer in ('top','bottom') else SC['inner']
def single(layer,w,carrier=None):
    d=dict(_s(layer,w,carrier)); zs,ts=k(layer); d['z0']*=zs; d['ps_mm']*=ts; return d
def pair(layer,w,g,carrier=None):
    d=dict(_p(layer,w,g,carrier)); zs,ts=k(layer); d['zodd']*=zs; d['odd_ps_mm']*=ts; return d
out=[]
for iface,r in worst.items():
    j=[j for j in run_all.JOBS if j['iface']==iface and j['label']==r['label'] and j['corner']==r['corner']][0]
    field2d.single, field2d.pair = single, pair
    a=engine.run_link(run_all.CU,run_all.PADS,j['legs'],j['io'],j['rate'],j['mask'],run_all.XT,j['carrier'],j['extra'],j['taps'])
    field2d.single, field2d.pair = _s, _p
    out.append(dict(iface=iface,label=r['label'],corner=r['corner'],base=round(r['mask_margin_mV'],1),openems_lines=round(a['mask_margin_mV'],1),pass_base=r['pass_'],pass_new=a['pass_']))
    print(out[-1],flush=True)
json.dump(out,open(_os.path.join(RES, 'openems-line-values.json'),'w'),indent=1)
