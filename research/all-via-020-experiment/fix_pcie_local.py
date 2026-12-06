"""Reproduce final PCIe local land connection and calibrated-delay tuning.
Uses the repository tuner with unchanged electrical/spacing masks. No new vias.
"""
from pathlib import Path
import json,os,subprocess,sys
E=Path(__file__).resolve().parent;c=json.load(open(E/'copper-si-fix-a.json'));v=max([v for v in c['vias'] if v['net']=='PCIE20_TXN'],key=lambda v:v['x'])
c['traces'].append(dict(net=v['net'],layer='bottom',w=.1,pts=[dict(x=v['x'],y=v['y']),dict(x=25.5,y=-18.672)],_si_fix='explicit C146 via-to-land connection'))
cp=E/'copper-pcie-explicit.json';rp=E/'routes-pcie-explicit.json';cp.write_text(json.dumps(c));rp.write_text(json.dumps(dict(nets={n:dict(segs=[t for t in c['traces'] if t['net']==n],vias=[v for v in c['vias'] if v['net']==n]) for n in ['PCIE20_TXP','PCIE20_TXN']})))
env=dict(os.environ,DELAY='1',HOLE_RULE='1',MIN_L='.25',AMPS='.3,.2,.1,.05',ROUTES=str(rp),COPPER=str(cp));subprocess.run([sys.executable,str(E/'tune_pairs_experiment.py')],env=env,check=True)
