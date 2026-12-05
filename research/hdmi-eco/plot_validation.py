"""Export model-only figures; these are not measured/compliance eyes."""
import json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
O=Path(__file__).resolve().parent/'validation'
data=json.loads((O/'hdmi-frequency-results.json').read_text())['results']
fig,axes=plt.subplots(4,2,figsize=(10,10),sharex=True,sharey=True)
for i,base in enumerate(['HDMI_TX_CLK','HDMI_TX_D0','HDMI_TX_D1','HDMI_TX_D2']):
    for j,case in enumerate(['baseline','updated']):
        q=next(r for r in data if r['case']==case and r['pair']==base and r['rate_Mbps']==6000 and r['corner']['name']=='nominal')
        f=np.load(O/f'{case}-{base}-6000-periodic.npz');vd=f['vn']-f['vp'];sps=int(f['sps']);ui=float(f['ui_ps']);n=len(vd)
        lag=round(q['alignment_lag_ps']/(ui/sps));center=lag+q['best_phase_samples'];off=np.arange(-sps,sps)
        samples=vd[(np.arange(len(f['bits']))*sps+center)%n];bits=f['bits']
        assert abs((samples[bits==1].min()-samples[bits==0].max())*1000-q['eye_height_mV'])<1e-6,'Waveform/result mismatch'
        for k in range(len(f['bits'])):axes[i,j].plot(off*ui/sps,vd[(k*sps+center+off)%n]*1000,color='#215a88',alpha=.06,lw=.5)
        axes[i,j].set_title(f'{base.removeprefix("HDMI_TX_")} — {case}; model opening {q["eye_height_mV"]:.0f} mV',fontsize=10)
        axes[i,j].grid(alpha=.2);axes[i,j].axvline(0,c='gray',lw=.5)
        if j==0:axes[i,j].set_ylabel('Differential voltage (mV)')
        if i==3:axes[i,j].set_xlabel('Time from selected sample phase (ps)')
fig.suptitle('6 Gb/s PRBS circuit screening — generic I/O, no HDMI compliance mask',fontsize=12)
fig.tight_layout(rect=(0,0,1,.96));fig.savefig(O/'hdmi-model-eyes.png',dpi=150)
corners=['nominal','max_cap','P_max_N_typ','P_typ_N_max','high_loading'];bases=['HDMI_TX_CLK','HDMI_TX_D0','HDMI_TX_D1','HDMI_TX_D2']
a=np.array([[next(q['eye_height_mV'] for q in data if q['case']=='updated' and q['pair']==b and q['rate_Mbps']==6000 and q['corner']['name']==c) for c in corners] for b in bases])
fig,ax=plt.subplots(figsize=(9,3.5));im=ax.imshow(a,cmap='RdYlGn',vmin=-100,vmax=1000,aspect='auto')
for i in range(4):
    for j in range(5):ax.text(j,i,f'{a[i,j]:.0f}',ha='center',va='center',fontsize=10)
ax.set_xticks(range(5),['Nominal','Max C','P max/N typ','P typ/N max','High loading']);ax.set_yticks(range(4),['CLK*','D0','D1','D2'])
ax.set_title('Model eye height (mV), 6 Gb/s; *CLK is an over-rate PRBS stress case')
fig.colorbar(im,ax=ax,label='mV');fig.tight_layout();fig.savefig(O/'hdmi-loading-corners.png',dpi=150)
