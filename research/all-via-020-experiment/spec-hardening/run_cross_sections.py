from pathlib import Path
import json
from cross_section_solver import solve
G=Path(__file__).resolve().parent;rows=[]
for layer,h in [('outer',.111),('inner',.115)]:
 r=solve(layer=layer,h=h,thickness=0,er=4.2,mask=0);r['case']='old_openems_geometry_reference';rows.append(r);print(layer,r['case'],round(r['single_or_odd_Z_ohm'],2),flush=True)
for layer in ['outer','inner']:
 for w in [.1,.16]:
  for gap in [None,.1]:
   r=solve(layer=layer,width=w,gap=gap);r['case']='selected_stackup_nominal_screen';rows.append(r);print(layer,w,gap,round(r['single_or_odd_Z_ohm'],2),r['differential_Z_ohm'],flush=True)
(G/'simulations/cross-section-screening.json').write_text(json.dumps(dict(classification='Supplementary cross-section estimate; not calibrated signoff. Mesh/domain convergence and matching reference coupons must be reviewed before layout decisions.',results=rows),indent=2)+'\n')
