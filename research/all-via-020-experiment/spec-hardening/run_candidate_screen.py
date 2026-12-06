"""Rerun existing repository screening suites on previously adapted isolated inputs.
Does not publish, reroute, relax thresholds or equate generic eyes to signoff.
"""
from pathlib import Path
import os,sys,json,time,subprocess,shutil,concurrent.futures
G=Path(__file__).resolve().parent;case=G/sys.argv[1];S=Path('/workspace/rk3566-clearance-sim');out=case/'simulations';out.mkdir(exist_ok=True);record=json.load(open(case/'simulation-adapter.json'));assert Path(record['candidate'])==case.resolve()
env=dict(os.environ,PYTHONPATH='/workspace/cm4-hdmi-eco/.python-deps',PATH='/workspace/si-tools/extracted/usr/bin:'+os.environ['PATH'],TMPDIR='/workspace/rk3566-simulation-tmp',COPPER=str((case/'copper.json').resolve()),PLANES=str((case/'planes.json').resolve()))
Path(env['TMPDIR']).mkdir(exist_ok=True)
jobs=[('ddr-all-nets',['research/hdmi-eco/ddr_all_nets.py']),('hdmi-frequency',['research/hdmi-eco/hdmi_frequency_sweep.py']),('operating-clock',['research/hdmi-eco/operating_clock_sim.py']),('native-pair-sim',['source/route/pair_sim.py']),('dphy',['source/si/dphy_check.py']),('rules',['source/si/rules_check.py']),('material-carrier',['research/hdmi-eco/board_validation_checks.py','/workspace/cm4-compatibility/audit/cm4io.zip'])]
requested=set(sys.argv[2:])
if requested:
 assert requested<=set(n for n,args in jobs),requested
 jobs=[job for job in jobs if job[0] in requested]
def run(job):
 name,args=job;start=time.monotonic()
 with (out/(name+'.log')).open('w') as f:r=subprocess.run([sys.executable,*args],cwd=S,env=env,stdout=f,stderr=subprocess.STDOUT)
 result=dict(name=name,command=[sys.executable,*args],exit_code=r.returncode,seconds=round(time.monotonic()-start,2));print(result,flush=True);return result
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:results=list(pool.map(run,jobs))
files_by_job={'ddr-all-nets':['ddr-all-nets.json'],'hdmi-frequency':['hdmi-frequency-results.json','topology-checks.json'],'operating-clock':['operating-clock-results.json'],'dphy':['dphy.json'],'rules':['rules.json'],'material-carrier':['material-sensitivity.json','carrier-pad-fit.json','ddr-calibration-references.json']}
selected_files={f for name,args in jobs for f in files_by_job.get(name,[])}
for folder in [S/'research/hdmi-eco/validation',S/'source/si/out']:
 for f in folder.glob('*.json'):
  if f.name in selected_files:shutil.copy2(f,out/f.name)
shutil.copy2(S/'source/route/ddr_timing.json',out/'ddr-timing.json');(out/'runs.json').write_text(json.dumps(dict(classification='Repository generic screening; not full hardware compliance',candidate=str(case),runs=results),indent=2)+'\n');assert all(r['exit_code']==0 for r in results),results
