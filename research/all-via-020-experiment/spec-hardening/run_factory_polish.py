"""Reproducible local shove with hard manufacturer hole rules and fixed clock.
Optimizer output is always experimental until independent gates are rerun.
"""
from pathlib import Path
import json,os,sys,hashlib,subprocess,time
G=Path(__file__).resolve().parent;source=Path(sys.argv[1]).resolve();output=Path(sys.argv[2]).resolve();step=sys.argv[3];rounds=sys.argv[4];assert not output.exists(),'Use a fresh output path; preserve prior candidates'
c=json.load(open(source));fixed={'HDMI_TX_CLKP','HDMI_TX_CLKN'};ns=sorted({x['net'] for k in ['traces','vias'] for x in c[k]}-fixed);options=dict(STRICT_OUTER_PADS='1',SOFT_OUTER_DIAGNOSTIC='1',HARD_FACTORY_HOLES='1',DRILL_ALL='1',STEP=step,ROUNDS=rounds,MOVABLE_NETS=','.join(ns));options.update({k:os.environ[k] for k in ['LOCAL_BOX','HARD_OUTER_ORIG_VIAS','DIAG_FIXED','ELASTIC_DIAGNOSTIC'] if k in os.environ});env=dict(os.environ,**options);script=G.parent/'global_nudge.py';log=output.with_suffix('.log');start=time.time()
with log.open('w') as f:r=subprocess.run([sys.executable,str(script),str(source),str(output)],env=env,stdout=f,stderr=subprocess.STDOUT)
record=dict(classification='Experimental optimization, not acceptance or SI evidence',input=str(source),output=str(output),input_sha256=hashlib.sha256(source.read_bytes()).hexdigest(),solver_sha256=hashlib.sha256(script.read_bytes()).hexdigest(),contact_helper_sha256=hashlib.sha256((G.parent/'contact_geometry.py').read_bytes()).hexdigest(),options=options,exit_code=r.returncode,seconds=time.time()-start,linear_solver_failed='LP failed' in log.read_text(),output_created=output.exists())
if output.exists():
 # Preserve exact frozen copper rather than sub-micron canonical-node snapping.
 keep=json.load(open(G/'clock-common-3ps-checked/copper.json'));out=json.load(open(output))
 for k in ['traces','vias']:out[k]=[x for x in out[k] if x['net'] not in fixed]+[x for x in keep[k] if x['net'] in fixed]
 output.write_text(json.dumps(out)+'\n');record['output_sha256']=hashlib.sha256(output.read_bytes()).hexdigest();record['exact_frozen_clock_source']='clock-common-3ps-checked'
output.with_suffix('.run.json').write_text(json.dumps(record,indent=2)+'\n');print(record,flush=True)
