"""Actual-topology PCIe module screening, including full via barrels/branches.
Reuses repository RLGC frequency solver; generic 50-ohm ports, not compliance.
"""
from pathlib import Path
import json,sys,types
import numpy as np
E=Path(__file__).resolve().parent;R=E.parents[1];sys.path.insert(0,str(R/'research/hdmi-eco'))
from topology_channel import Channel
from network_frequency import Network
from hdmi_frequency_sweep import eye
from hdmi_network import prbs
pads=json.load(open(R/'source/design/pads.json'))['pads'];rows=[];bits=prbs();sps=64;ui=200.;n=len(bits)*sps;freq=np.fft.rfftfreq(n,ui/sps*1e-12);wave=np.repeat(np.array(bits)*2-1,sps);spec=np.fft.rfft(wave);filt=np.exp(-.5*(2*np.pi*freq*40/2.563e12)**2)
final_case=sys.argv[1] if len(sys.argv)>1 else 'si-fix-d'
for case in ['si-fix-a',final_case]:
 cu=json.load(open(E/case/'copper.json'));outs=[];paths={}
 for side,ref in [('P','C145'),('N','C146')]:
  net='PCIE20_TX'+side;m=Channel(cu,pads,net,side.lower());paths[net]=m.main_path('U1',ref);m.pads['J2']=m.pads[ref]
  c=types.SimpleNamespace(edges=[],pads={'J22':'rx','Module1':'rx'},via_nodes=[])
  network=Network(m,c,dict(connector_L=0,connector_C=0,via_cap=.3,tan_delta=.02),0,port_mode=True)
  network.extra_caps += [(network.tx,.3e-12),(network.rx,.8e-12)]
  h=np.zeros(len(freq),dtype=complex)
  for i,f in enumerate(freq):
   if f>60e9:break
   if abs(spec[i])>1e-12:h[i]=network.solve(f)[0]
  outs.append(np.fft.irfft(spec*h*filt,n=n)*.55*(1 if side=='P' else -1))
 vp,vn=outs;assert np.isfinite(outs).all()
 def cross(v):
  th=(np.percentile(v,95)+np.percentile(v,5))/2;ix=np.where((v[:-1]-th)*(v[1:]-th)<0)[0]
  return [(i+(th-v[i])/(v[i+1]-v[i]))*ui/sps for i in ix]
 a,b=map(cross,outs);row=dict(case=case,rate_Mbps=5000,finite=True,crossing_skew_ps=float(np.mean([min(abs(x-y) for y in b) for x in a])),topology=paths,**eye(vp-vn,bits,ui,sps));rows.append(row);print(json.dumps(row),flush=True)
(E/final_case/'simulations/pcie-topology.json').write_text(json.dumps(dict(classification='Generic module U1-to-AC-cap screening; uncoupled channels, assumed 50-ohm ports, 0.3pF source/0.8pF load. Not PCIe compliance or carrier link validation.',results=rows),indent=2)+'\n')
