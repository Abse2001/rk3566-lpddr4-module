"""Stationary PRBS response from the actual-topology linear RLGC circuit.

No adaptive time stepping is needed for a linear network. Uses exact periodic
Fourier tones, not interpolated response samples. I/O and material assumptions
are explicit. Vendor and coupled-channel signoff remains blocked.
"""
import json,math,sys,concurrent.futures,os
from pathlib import Path
import numpy as np
from hdmi_network import build_models,prbs,OUT
from network_frequency import Network
def eye(vd,bits,ui,sps):
    ref=np.repeat(np.array(bits)*2-1,sps);n=len(ref)
    corr=np.fft.irfft(np.fft.rfft(vd-vd.mean())*np.conj(np.fft.rfft(ref)),n=n)
    lag=int(np.argmax(corr));heights=[]
    for phase in range(sps):
        ix=(np.arange(len(bits))*sps+phase+lag)%n;y=vd[ix];b=np.array(bits)
        heights.append(float(y[b==1].min()-y[b==0].max()))
    return {'eye_height_mV':max(heights)*1000,'positive_eye_width_ps':sum(h>0 for h in heights)/sps*ui,
            'alignment_lag_ps':lag*ui/sps,'best_phase_samples':int(np.argmax(heights))}
def task(job,models):
    case,base,rate,co=job;sps=co.get('sps',64);ui=1e6/rate;bits=[0,1]*64 if co.get('pattern')=='clock' else prbs();n=len(bits)*sps
    freq=np.fft.rfftfreq(n,ui/sps*1e-12);limit=co.get('band_GHz',60)*1e9
    current=np.repeat(bits,sps)*.01
    ip=np.fft.rfft(current);inn=np.fft.rfft(.01-current)
    excited=(abs(ip)+abs(inn))>1e-12
    h=[]
    for side in ['P','N']:
        m,c,_,_=models[(case,base+side)];network=Network(m,c,co,0 if side=='P' else 1)
        hh=np.zeros(len(freq),dtype=complex)
        for i,f in enumerate(freq):
            if f>limit:break
            if not excited[i]:continue
            hh[i]=network.solve(f)
        h.append(hh)
    rise=co.get('rise_ps',40);sigma=rise/2.563e12
    filt=np.exp(-.5*(2*np.pi*freq*sigma)**2)
    vp=3.3+np.fft.irfft(ip*h[0]*filt,n=n);vn=3.3+np.fft.irfft(inn*h[1]*filt,n=n)
    vd=vn-vp
    out=dict(case=case,pair=base,rate_Mbps=rate,corner=co,finite=bool(np.isfinite(vd).all()),**eye(vd,bits,ui,sps))
    out['common_mode_min_V']=float(((vp+vn)/2).min());out['common_mode_max_V']=float(((vp+vn)/2).max())
    # Delay imbalance from corresponding steady-state threshold crossings.
    def cross(v):
        th=(np.percentile(v,95)+np.percentile(v,5))/2;ix=np.where((v[:-1]-th)*(v[1:]-th)<0)[0]
        return np.array([(i+(th-v[i])/(v[i+1]-v[i]))*ui/sps for i in ix])
    a,b=cross(vp),cross(vn)
    out['crossing_skew_ps']=float(np.mean([min(abs(x-b)) for x in a])) if len(a) and len(b) else None
    if co['name']=='nominal':
        np.savez_compressed(OUT/f'{case}-{base}-{rate}-periodic.npz',vp=vp,vn=vn,ui_ps=ui,bits=bits,sps=sps)
    return out
def run():
    models=build_models();corners=[{'name':'nominal','C':[.25,.25],'Lg':1},
       {'name':'max_cap','C':[.32,.32],'Lg':2},
       {'name':'P_max_N_typ','C':[.32,.25],'Lg':2},
       {'name':'P_typ_N_max','C':[.25,.32],'Lg':2},
       {'name':'high_loading','C':[.32,.32],'Lg':2,'receiver_C':1,'via_cap':.45,'pad_C':.08,'connector_L':1,'connector_C':.4,'delay_scale':1.05,'loss_scale':1.5,'tan_delta':.025}]
    jobs=[]
    for rate in [3400,6000]:
        for base in ['HDMI_TX_CLK','HDMI_TX_D0','HDMI_TX_D1','HDMI_TX_D2']:
            jobs.append(('baseline',base,rate,corners[0]));jobs += [('updated',base,rate,c) for c in corners]
    results=[];errors=[]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        fs={pool.submit(task,j,models):j for j in jobs}
        for f in concurrent.futures.as_completed(fs):
            try:r=f.result();results.append(r);print(r['case'],r['pair'],r['rate_Mbps'],r['corner']['name'],round(r['eye_height_mV'],2),round(r['positive_eye_width_ps'],2),flush=True)
            except Exception as e:errors.append({'job':str(fs[f]),'error':str(e)});print('ERROR',str(e),flush=True)
    output={'classification':'geometry-derived linear circuit screening; not HDMI compliance',
       'scope':'Module and official CM4IO HDMI0 copper, full via barrels/stubs and actual ESD pad locations. Generic TMDS current driver/receiver; idealized planes, uncoupled analytical RLGC, approximate skin/dielectric loss and pad spreading.',
       'limits':'No verified vendor I/O models, measured ESD/mating/HDMI-connector/cable S-parameters, mutual field extraction or HDMI receiver mask. The clock pair is exercised with PRBS at data-lane rates as an edge-stress test, not a negotiated TMDS clock waveform.',
       'results':results,'errors':errors,'signoff':'BLOCKED'}
    (OUT/'hdmi-frequency-results.json').write_text(json.dumps(output,indent=2)+'\n')
    assert not errors,errors
if __name__=='__main__':run()
