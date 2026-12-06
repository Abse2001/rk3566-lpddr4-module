"""Final clock correction: preserve existing ESD pad copper, tune the N route.
The earlier extra pad spur closed the extreme stress eye and is rejected.
"""
from pathlib import Path
import json,os,subprocess,sys
E=Path(__file__).resolve().parent;c=json.load(open(E/'copper-pcie-explicit.json'));c['traces']=[t for t in c['traces'] if t.get('_si_fix')!='explicit D8 via-to-land connection'];cp=E/'copper-hdmi-no-spur.json';rp=E/'routes-hdmi-no-spur.json';cp.write_text(json.dumps(c));rp.write_text(json.dumps(dict(nets={n:dict(segs=[t for t in c['traces'] if t['net']==n],vias=[v for v in c['vias'] if v['net']==n]) for n in ['HDMI_TX_CLKP','HDMI_TX_CLKN']})))
env=dict(os.environ,DELAY='1',HOLE_RULE='1',MIN_L='.25',AMPS='.6,.5,.4,.3,.2,.1,.05',ROUTES=str(rp),COPPER=str(cp));subprocess.run([sys.executable,str(E/'tune_pairs_experiment.py')],env=env,check=True)
