"""Actual module topology through both AC caps to J2, with 85-ohm diff ports.
Uncoupled analytical RLGC, generic package/load parasitics; not PCIe signoff.
"""
from pathlib import Path
import json,sys
import numpy as np
G=Path(__file__).resolve().parent;R=G.parents[2];sys.path.insert(0,str(R/'research/hdmi-eco'))
from topology_channel import Channel
from network_frequency import Network
from hdmi_frequency_sweep import eye
from hdmi_network import prbs
pads=json.load(open(R/'source/design/pads.json'))['pads'];rows=[];bits=prbs();sps=64;ui=200.;n=len(bits)*sps;freq=np.fft.rfftfreq(n,ui/sps*1e-12);spec=np.fft.rfft(np.repeat(np.array(bits)*2-1,sps));filt=np.exp(-.5*(2*np.pi*freq*40/2.563e12)**2)
for case in ['reference-layer-cleared','pcie-width-checked']:
 cu=json.load(open(G/case/'copper.json'))
 for corner,load,via,esl in [('nominal',.8,.3,.15),('high_loading',1.2,.45,.3)]:
  outs=[];paths={}
  for side,capref in [('P','C145'),('N','C146')]:
   net='PCIE20_TX'+side;m=Channel(cu,pads,net,'m'+side.lower());c=Channel(cu,pads,net+'_C','c'+side.lower());paths[net]=dict(before_cap=m.main_path('U1',capref),after_cap=c.main_path(capref,'J2'));m.pads['J2']=m.pads[capref];c.pads['Module1']=c.pads[capref];c.pads['J22']=c.pads['J2'];co=dict(port_impedance=42.5,series_cap_nF=100,connector_L=esl,connector_C=0,via_cap=via,secondary_via_cap=via,tan_delta=.02)
   network=Network(m,c,co,0,port_mode=True);network.extra_caps += [(network.tx,.3e-12),(network.rx,load*1e-12)]
   h=np.zeros(len(freq),dtype=complex)
   for i,f in enumerate(freq):
    if f>60e9:break
    if abs(spec[i])>1e-12:h[i]=network.solve(f)[0]
   outs.append(np.fft.irfft(spec*h*filt,n=n)*.55*(1 if side=='P' else -1))
  vp,vn=outs;assert np.isfinite(outs).all()
  def cross(v):
   th=(np.percentile(v,95)+np.percentile(v,5))/2;ix=np.where((v[:-1]-th)*(v[1:]-th)<0)[0];return [(i+(th-v[i])/(v[i+1]-v[i]))*ui/sps for i in ix]
  a,b=map(cross,outs);row=dict(case=case,corner=corner,rate_Mbps=5000,finite=True,crossing_skew_ps=float(np.mean([min(abs(x-y) for y in b) for x in a])),paths=paths,**eye(vp-vn,bits,ui,sps));row['eye_fraction_of_ideal_2200mV']=row['eye_height_mV']/2200.;rows.append(row);print(case,corner,row['eye_height_mV'],row['crossing_skew_ps'],flush=True)
(G/'simulations/pcie-module-channel.json').write_text(json.dumps(dict(classification='Actual module topology with assumed 85-ohm differential source/load ports and capacitor ESL, generic pad/via parasitics; uncoupled model, no vendor transmitter/receiver/package models or carrier/endpoint link. Not PCIe compliance.',results=rows),indent=2)+'\n')
