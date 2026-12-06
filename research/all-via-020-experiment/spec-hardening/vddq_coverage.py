"""Extend DC coverage to the rail omitted by the native current table.
Currents are explicit load scenarios, not verified controller workload bounds.
The 185mA memory figure is Samsung table55 IDD4RQ, dual-channel 4266Mbps.
The native resistor network is reused unchanged, with an explicit U1/U2 split.
"""
from pathlib import Path
import sys,json,math,os
E=Path(__file__).resolve().parents[1];R=E.parents[1];G=E/'spec-hardening';sys.path.insert(0,str(R/'source/si'));import power_dc as P
sys.path.insert(0,str(E));from geometry_inputs import load_pads
case=G/os.environ.get('SOURCE_CASE','ddr-checked');c=json.load(open(case/'copper.json'));pl=json.load(open(case/'planes.json'));pads=load_pads(R,c)['pads'];rows=[]
# 1% resistors and 1% output-reference accuracy. FB current is not included here.
vnom=.55*(1+1800/20000);vmin=.55*.99*(1+1800*.99/(20000*1.01));vmax=.55*1.01*(1+1800*1.01/(20000*.99))
for amps in [.185,.25,.3,.4,.5]:
 P.CUR={'VCC0V6_DDR':amps};P.SHARE={'VCC0V6_DDR':{'U2':.185/amps,'U1':1-.185/amps}};r=P.run(c,pl,pads)[0]
 for k in ['via_currents','over_pieces']:r.pop(k,None)
 r.update(assumed_total_current_A=amps,assumed_memory_current_A=.185,assumed_controller_current_A=amps-.185,source_worst_low_V=vmin,estimated_low_load_voltage_V=vmin-r['drop_mV']/1000,meets_0p57V_static_floor=vmin-r['drop_mV']/1000>=.57,ldo_current_rating_A=.5)
 r['junction_estimates_C']={str(ta):ta+(1.8-vnom)*amps*176.9 for ta in [25,60,85]};rows.append(r);print(amps,'drop',r['drop_mV'],'mV; minimum',r['estimated_low_load_voltage_V'],'V',flush=True)
(case/'vddq-coverage.json').write_text(json.dumps(dict(classification='Load scenarios, not measured rail qualification. Native model had no VCC0V6_DDR entry.',nominal_voltage_V=vnom,divider_reference_worst_low_V=vmin,divider_reference_worst_high_V=vmax,thermal_assumption='TI DBV JEDEC RthetaJA176.9 C/W, Vin1.8 V, excludes quiescent power. Actual board and ambient require qualification.',results=rows),indent=2,default=lambda x:x.item() if hasattr(x,'item') else str(x))+'\n')
