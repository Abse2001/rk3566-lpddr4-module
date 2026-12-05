"""Run original repository SI tests, preserving logs and exit codes."""
import os,sys,json,subprocess,time,concurrent.futures,shutil
from pathlib import Path
R=Path(__file__).resolve().parents[2]; O=R/'research/hdmi-eco/si'
base=os.environ.copy();base['PATH']='/workspace/si-tools/extracted/usr/bin:'+base['PATH']
base['PYTHONPATH']='/workspace/cm4-hdmi-eco/.python-deps'+os.pathsep+base.get('PYTHONPATH','')
base['PYTHONUNBUFFERED']='1'
# Isolate native scripts and fixed relative input paths for each case.
for case in ['baseline','updated']:
    target=Path('/tmp/cm4-si-cases')/case/'source'
    (target/'route').mkdir(parents=True,exist_ok=True)
    (target/'design').mkdir(exist_ok=True)
    (target/'si/out').mkdir(parents=True,exist_ok=True)
    for sub in ['route','si']:
        for src in (R/'source'/sub).glob('*.py'):shutil.copyfile(src,target/sub/src.name)
    for name in ['ddr.lane.routed.json','ddr_timing.json','fixed.json','via_cal.json']:
        shutil.copyfile(R/'source/route'/name,target/'route'/name)
    shutil.copyfile(O/(case+'-pads.json'),target/'design/pads.json')
    shutil.copyfile(R/'source/design/currents.json',target/'design/currents.json')
def run(name,args,extra=None):
    env=base.copy();env.update(extra or {});start=time.monotonic()
    if name.startswith(('baseline-','updated-')):
        case=name.split('-')[0]
        args=[str(Path('/tmp/cm4-si-cases')/case/args[0])]+args[1:]
    with (O/(name+'.txt')).open('w') as f:
        p=subprocess.run([sys.executable]+args,cwd=R,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=1800)
    result={'name':name,'exit_code':p.returncode,'seconds':round(time.monotonic()-start,2),'command':[sys.executable]+args,'environment':extra or {}}
    (O/(name+'-run.json')).write_text(json.dumps(result,indent=2)+'\n')
    print(name,p.returncode,flush=True);return result
jobs=[]
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
    for case in ['baseline','updated']:
        env={'COPPER':str(O/(case+'-copper.json')),'PLANES':str(O/(case+'-planes.json'))}
        jobs.append(pool.submit(run,case+'-pair-delay',['source/route/pair_delay.py'],env))
        jobs.append(pool.submit(run,case+'-pair-ngspice',['source/route/pair_sim.py'],env))
    for rate in ['2112','3120']:
        jobs.append(pool.submit(run,'ddr-ngspice-'+rate,['source/route/ddr_sim.py',str(O/'ddr-board-precision.json'),rate],{'VDDQ':'0.6'}))
    results=[j.result() for j in jobs]
for case in ['baseline','updated']:
    env={'COPPER':str(O/(case+'-copper.json')),'PLANES':str(O/(case+'-planes.json'))}
    for name,script in [('dphy','source/si/dphy_check.py'),('rules','source/si/rules_check.py')]:
        results.append(run(case+'-'+name,[script],env))
        output=Path('/tmp/cm4-si-cases')/case/'source/si/out'/({'dphy':'dphy.json','rules':'rules.json'}[name])
        if output.exists():shutil.copyfile(output,O/(case+'-'+name+'.json'))
(O/'runs.json').write_text(json.dumps(results,indent=2)+'\n')
