import os as _os
HERE = _os.path.dirname(_os.path.abspath(__file__)); FS = _os.path.dirname(HERE)
RES = _os.path.join(HERE, 'results'); _os.makedirs(RES, exist_ok=True)
import sys, os, json, math, numpy as np
sys.path.insert(0, FS); os.chdir(FS); os.environ['FIELD_RO']='1'
import field2d
field2d.MASK_ER=1.0
geo={'ms':dict(t=0.0025,below=[(0.111,4.2)],above=None),'sl':dict(t=0.0025,below=[(0.115,4.2)],above=[(0.748,4.2)])}
out={}
for case,st in geo.items():
    C=field2d._solve('top',[0.11],0,True,st)[0,0]; C0=field2d._solve('top',[0.11],0,False,st)[0,0]
    L=field2d.MU0*field2d.E0/C0
    z=math.sqrt(L/C); ps=math.sqrt(L*C)*1e12/1e3
    d=np.loadtxt(_os.path.join(FS, '..', '..', 'hdmi-eco', 'si', f'openems-{case}.s2p'),comments='#')
    f=d[:,0]; s11=d[:,1]+1j*d[:,2]; s21=d[:,3]+1j*d[:,4]; Z0=50
    A=((1+s11)*(1-s11)+s21*s21)/(2*s21); B=Z0*((1+s11)**2-s21**2)/(2*s21); Cc=((1-s11)**2-s21**2)/(Z0*2*s21)
    band=(f>=1e9)&(f<=6e9)
    zc=np.sqrt(B/Cc)[band].real
    gl=np.arccosh(A[band]); beta=np.abs(gl.imag); w=2*np.pi*f[band]
    td=np.median(beta/w)*1e12/2.6
    out[case]=dict(field2d_z0=round(z,2),openems_z0=round(float(np.median(zc)),2),field2d_ps_mm=round(ps,3),openems_ps_mm=round(float(td),3))
    print(case,out[case])
json.dump(out,open(_os.path.join(RES, 'field-solver-vs-openems.json'),'w'),indent=1)
