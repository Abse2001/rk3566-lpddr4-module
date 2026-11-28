#!/bin/bash
# dc.sh <workdir>: the DC current audit, one line per net that is not PASS
cd "$(dirname "$0")/.."; python3 - "$1" <<'PY'
import json,sys
sys.path.insert(0,'si'); import power_dc
F=sys.argv[1]
cu=json.load(open(F+'/copper.json')); pl=json.load(open(F+'/planes.json')); pads=json.load(open('design/pads.json'))['pads']
for r in power_dc.run(cu,pl,pads):
    if 'level' not in r or r['level']=='PASS': continue
    print(f"{r['level']:4s} {r['net']:14s} {r['amps']}A viaMax {float(r['via_max_A']):.2f} >0.6:{r['vias_over_warn']} >1.0:{r['vias_over_fail']} runs {[tuple(float(x) if not isinstance(x,str) else x for x in q) for q in r['runs_over'][:2]]} necks {r['necks_over']} drop {r['drop_mV']:.0f}mV {r['not_joined'][:3]}")
    if r['vias_over_warn']: print('      hot vias',sorted([(round(x,2),round(y,2),round(i,2)) for x,y,i in r['via_currents'] if i>0.6],key=lambda q:-q[2])[:8])
PY
