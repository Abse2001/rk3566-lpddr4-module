"""Extend the repository's original generic DDR eye test to all routed nets.

Uses the original ddr_sim.py without changing its generic I/O assumptions.
This checks finite PRBS channel behavior; it is not JEDEC/device signoff.
"""
import json,sys,os,importlib.util,concurrent.futures,subprocess,tempfile,types
from pathlib import Path
R=Path(__file__).resolve().parents[2];O=R/'research/hdmi-eco/validation';IN=R/'research/hdmi-eco/si'
def worker(job):
    names,rate=job;sys.argv=['ddr_sim',str(IN/'ddr-board-precision.json'),str(rate)];os.environ['VDDQ']='0.6'
    spec=importlib.util.spec_from_file_location('original_ddr',R/'source/route/ddr_sim.py');s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)
    native_run=subprocess.run
    def bounded_run(*a,**kw):kw.setdefault('timeout',180);return native_run(*a,**kw)
    s.subprocess=types.SimpleNamespace(run=bounded_run)
    t,v,pat=s.run(names,invert=(names[1],) if len(names)>1 else ())
    assert t[-1]>=len(pat)*s.UI,(names,rate,'incomplete transient')
    y=v[0] if len(names)==1 else [a-b for a,b in zip(v[0],v[1])]
    h,w,_=s.eye(t,y,pat,s.T['delay_ps'][names[0]])
    import numpy as np
    skew=None
    if len(names)>1:
        def cross(x):
            th=(max(x)+min(x))/2
            return [t[i-1]+(th-x[i-1])/(x[i]-x[i-1])*(t[i]-t[i-1]) for i in range(1,len(x)) if (x[i-1]-th)*(x[i]-th)<0]
        a,b=map(cross,v);skew=sum(min(abs(x-y) for y in b) for x in a[10:60])/len(a[10:60])
    return {'nets':names,'rate_MTs':rate,'eye_height_mV':h*1000,'eye_width_ps':w,'UI_ps':s.UI,'crossing_skew_ps':skew,'finite_waveform':bool(np.isfinite(y).all()),'complete_transient':True,'model_eye_open':h>0 and w>0}
def run():
    d=json.loads((IN/'ddr-board-precision.json').read_text());names=sorted({t['connection_name'] for t in d['traces'] if not t['connection_name'].startswith('power_') and t['connection_name']!='RZQ'})
    pairs=[(n,n.replace('_t_','_c_')) for n in names if '_t_' in n and n.replace('_t_','_c_') in names]
    jobs=[([n],rate) for rate in [2112,3120] for n in names]+[(list(p),rate) for rate in [2112,3120] for p in pairs]
    results=[];errors=[]
    with concurrent.futures.ProcessPoolExecutor(max_workers=4) as pool:
        fs={pool.submit(worker,j):j for j in jobs}
        for f in concurrent.futures.as_completed(fs):
            try:r=f.result();results.append(r);print(r['rate_MTs'],','.join(r['nets']),round(r['eye_height_mV'],1),round(r['eye_width_ps'],1),flush=True)
            except Exception as e:errors.append({'job':fs[f],'error':str(e)});print('ERROR',fs[f],str(e),flush=True)
    O.mkdir(exist_ok=True);(O/'ddr-all-nets.json').write_text(json.dumps({'classification':'all-net generic PRBS screening, not JEDEC compliance','net_count':len(names),'pair_count':len(pairs),'cases':len(jobs),'results':results,'errors':errors,'missing':'Vendor controller/memory IBIS, package/PDN/crosstalk and guaranteed PVT corners'},indent=2)+'\n')
    assert not errors,errors
if __name__=='__main__':run()
