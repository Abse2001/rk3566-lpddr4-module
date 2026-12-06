"""Equal-delay HDMI clock compensation experiment using the repository tuner.
No IO/capacitance assumptions or electrical masks are changed. Full gates follow.
"""
from pathlib import Path
import json,os,sys,subprocess
G=Path(__file__).resolve().parent;E=G.parent;delay=float(sys.argv[1]);P=G/f'clock-common-{delay:g}ps';P.mkdir(exist_ok=True);c=json.load(open(G/'strict-reference-checked/copper.json'));cp=P/'copper.json';cp.write_text(json.dumps(c));nets={}
for n in ['HDMI_TX_CLKP','HDMI_TX_CLKN']:nets[n]=dict(segs=[{k:v for k,v in t.items() if k!='net'} for t in c['traces'] if t['net']==n],vias=[v for v in c['vias'] if v['net']==n])
rp=P/'routes.json';rp.write_text(json.dumps(dict(nets=nets)));gp=P/'group.json';gp.write_text(json.dumps({'HDMI_TX_CLKP':delay}));env=dict(os.environ,COPPER=str(cp.resolve()),ROUTES=str(rp.resolve()),GROUP=str(gp.resolve()),DELAY='1',HOLE_RULE='1',DEV='.001',MIN_L='.3')
with (P/'tune.log').open('w') as f:subprocess.run([sys.executable,str(E/'tune_pairs_experiment.py')],env=env,stdout=f,stderr=subprocess.STDOUT,check=True)
print(P)
