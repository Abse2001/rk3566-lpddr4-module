"""A bounded lumped-element screening model, not an HDMI compliance simulation."""
import json,math
from pathlib import Path
import numpy as np
R=Path(__file__).resolve().parents[2];O=R/'research/hdmi-eco'
parts=json.loads((O/'added-components.json').read_text());d=json.loads((O/'eco-routed.json').read_text());baseline=json.loads((O/'baseline-board-data.json').read_text())
old={json.dumps(t['route'],sort_keys=True) for t in baseline['traces']}
new=[t for t in d['traces'] if json.dumps(t['route'],sort_keys=True) not in old]
results=[]
for p in parts[:8]:
 net=p['pads'][0]['net'];branch=next((t for t in new if t['net']==net),None)
 L=sum(math.dist((a['x'],a['y']),(b['x'],b['y'])) for a,b in zip(branch['route'],branch['route'][1:])) if branch else 0
 # Include half a pad in the branch estimate, and conservative package/return inductance.
 tau=(L+.175)*7e-12;Lg=2e-9;C=.32e-12;Cpad=.05e-12;Z0=50;Zstub=55
 def transfer(f):
  w=2*np.pi*np.maximum(f,1);load=1/(1j*w*C)+1+1j*w*Lg;t=np.tan(w*tau)
  zin=Zstub*(load+1j*Zstub*t)/(Zstub+1j*load*t)
  return 2/(2+Z0*(1/zin+1j*w*Cpad))
 f=np.array([2.99e9,3e9,3.01e9]);H=transfer(f);delay=-(np.unwrap(np.angle(H))[2]-np.unwrap(np.angle(H))[0])/(2*np.pi*(f[2]-f[0]))
 # 6 Gb/s NRZ screening with a nominal 30 ps transmitter edge. Actual TX/RX models are unavailable.
 bits=np.random.default_rng(3566).integers(0,2,8192);sps=64;rate=6e9;signal=np.repeat(bits*2-1,sps);freq=np.fft.rfftfreq(len(signal),1/(rate*sps))
 edge=np.exp(-.5*(2*np.pi*freq*(30e-12/2.563))**2)
 y=np.fft.irfft(np.fft.rfft(signal)*edge*transfer(freq),n=len(signal))
 eyes=[]
 for shift in range(-12,13):
  idx=(np.arange(len(bits))*sps+sps//2+shift)%len(y);z=y[idx];eye=(np.min(z[bits==1])-np.max(z[bits==0]))/2
  eyes.append(float(eye))
 results.append({'ref':p['ref'],'net':net,'added_signal_trace_mm':L,'assumed_max_device_C_pF':.32,'assumed_pad_C_pF':.05,'assumed_ground_and_package_L_nH':2,'nyquist_insertion_loss_dB':float(-20*np.log10(abs(H[1]))),'additional_group_delay_ps_at_3GHz':float(delay*1e12),'normalized_best_sampled_eye_opening_at_6Gbps':max(eyes)})
out={'status':'screening model only; not a compliance pass','limits':'No RK3566 transmitter/receiver IBIS, connector/channel S-parameters, measured parasitics or HDMI mask test. Capacitance mismatch, coupling and ESD clamping are not certified. Existing routed channel is not re-simulated.','results':results}
(O/'loading-model.json').write_text(json.dumps(out,indent=2))
print('Additional 3 GHz loss dB:',[round(r['nyquist_insertion_loss_dB'],3) for r in results])
print('Normalized sampled eye openings:',[round(r['normalized_best_sampled_eye_opening_at_6Gbps'],3) for r in results])
