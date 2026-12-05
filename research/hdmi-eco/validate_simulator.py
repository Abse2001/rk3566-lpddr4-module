"""Independent numerical checks for the new linear circuit simulator."""
import sys,os,json,math,tempfile,subprocess,types
from pathlib import Path
import numpy as np
from topology_channel import Channel
from network_frequency import Network
from hdmi_network import build_models,OUT
from hdmi_frequency_sweep import task
def run():
    checks=[]
    def pad(ref,x,y):return dict(ref=ref,names=['1'],net='test',x=x,y=y,w=.1,h=.1,shape='rect',layer='top')
    copper={'traces':[{'net':'test','w':.1,'layer':'top','pts':[{'x':0,'y':0},{'x':10,'y':0}]}],
            'vias':[{'net':'test','x':5,'y':0,'d':.25,'hole':.15}]}
    pads=[pad('U1',0,0),pad('J2',10,0)]
    before=Channel(copper,pads,'test','a_').main_path('U1','J2')
    copper['traces'].append({'net':'test','w':.1,'layer':'top','pts':[{'x':5,'y':0},{'x':5,'y':3}]});pads.append(pad('D1',5,3))
    after=Channel(copper,pads,'test','b_').main_path('U1','J2')
    assert abs(before['wire_mm']-10)<1e-9 and abs(after['wire_mm']-10)<1e-9
    checks.append({'test':'tee_branch_not_series_length','result':'PASS','main_mm':after['wire_mm'],'branch_mm':3})
    m=types.SimpleNamespace(edges=[dict(a='a',b='b',kind='wire',td=100,length=10,z0=50,width=.1,layer='top')],pads={'U1':'a','J2':'b'},via_nodes=[],net='analytic')
    c=types.SimpleNamespace(edges=[],pads={'Module1':'b','J22':'b'},via_nodes=[])
    co={'C':[.32,.32],'Lg':2};net=Network(m,c,co,0,port_mode=True,reference=True)
    err=[]
    for f in [1e8,1.7e9,3e9,7e9]:
        h,s=net.solve(f);err.append(max(abs(h-np.exp(-2j*np.pi*f*100e-12)),abs(s)))
    assert max(err)<1e-8,err
    checks.append({'test':'matched_line_analytic_transfer','result':'PASS','max_complex_error':max(err)})
    models=build_models();max_energy=0
    for (case,name),(m,c,_,_) in models.items():
        nn=Network(m,c,co,0,port_mode=True)
        for f in np.geomspace(1e7,1e10,64):
            a,b=nn.solve(f);max_energy=max(max_energy,float(abs(a)**2+abs(b)**2))
    assert max_energy<=1.001,max_energy
    checks.append({'test':'all_channels_passive_two_port_energy','result':'PASS','max_S11_squared_plus_S21_squared':max_energy})
    errors=[]
    for case,name in [('baseline','HDMI_TX_CLKP'),('updated','HDMI_TX_CLKP'),('baseline','HDMI_TX_D2N'),('updated','HDMI_TX_D2N')]:
        m,c,_,_=models[(case,name)];side=0 if name.endswith('P') else 1;nn=Network(m,c,co,side,port_mode=True,reference=True)
        lines=['* independent AC cross-check, lossless-line reference approximation','Vsrc vin 0 AC 1',f'Rsrc vin {m.pads["U1"]} 50',f'Rload {c.pads["J22"]} 0 50']
        lines+=m.spice(case,loss=0)+c.spice(case,loss=0)
        lines += [f'Rmate {m.pads["J2"]} {c.pads["Module1"]} .03']
        for ref,n in m.pads.items():
            if ref.startswith('D'):lines += [f'Cprot {n} esd .32p','Resd esd eg 1','Lesd eg 0 2n',f'Cpad {n} 0 .05p']
        with tempfile.TemporaryDirectory(prefix='si-ac-') as td:
            p=Path(td);out=p/'out.txt';cir=p/'ac.cir'
            lines += ['.ac dec 10 1G 10G','.control','run',f'wrdata {out} v({c.pads["J22"]}) v({m.pads["U1"]})','.endc','.end']
            cir.write_text('\n'.join(lines)+'\n');q=subprocess.run([os.environ.get('NGSPICE','ngspice'),'-b',str(cir)],capture_output=True,text=True,timeout=30)
            assert out.exists(),q.stderr
            (OUT/f'ac-check-{case}-{name}.log').write_text(q.stdout+q.stderr)
            data=np.atleast_2d(np.loadtxt(out));assert data.shape[1]==6 and len(data)>=10,(data.shape,q.stderr)
            for a in data:
                actual=2*(a[1]+1j*a[2]);expected=nn.solve(a[0])[0];errors.append(abs(actual-expected))
    assert max(errors)<.005,errors
    checks.append({'test':'independent_ngspice_AC_reference','result':'PASS','max_complex_S21_error':max(errors),'frequency_points_compared':len(errors)})
    for name in ['HDMI_TX_CLK','HDMI_TX_D1']:
        co={'name':'convergence','C':[.25,.25],'Lg':1};a=task(('updated',name,6000,co),models);b=task(('updated',name,6000,dict(co,sps=128)),models)
        dh=abs(a['eye_height_mV']-b['eye_height_mV']);dw=abs(a['positive_eye_width_ps']-b['positive_eye_width_ps'])
        assert dh<max(1,.02*abs(b['eye_height_mV'])) and dw<1e6/6000/32,(name,dh,dw)
        checks.append({'test':'periodic_waveform_sampling_convergence','pair':name,'result':'PASS','eye_height_difference_mV':dh,'eye_width_difference_ps':dw})
    co={'name':'convergence_high_load','C':[.32,.32],'Lg':2,'receiver_C':1,'via_cap':.45,'pad_C':.08,'connector_L':1,'connector_C':.4,'delay_scale':1.05,'loss_scale':1.5,'tan_delta':.025}
    a=task(('updated','HDMI_TX_CLK',6000,co),models);b=task(('updated','HDMI_TX_CLK',6000,dict(co,sps=128)),models)
    dh=abs(a['eye_height_mV']-b['eye_height_mV']);assert dh<1,(a,b)
    checks.append({'test':'closed_stress_corner_sampling_convergence','result':'PASS','eye_height_difference_mV':dh,'eye_height_at_128_samples_mV':b['eye_height_mV']})
    (OUT/'simulator-validation.json').write_text(json.dumps({'scope':'Numerical implementation checks only, not hardware validation','checks':checks},indent=2)+'\n')
    print(json.dumps(checks,indent=2))
if __name__=='__main__':run()
