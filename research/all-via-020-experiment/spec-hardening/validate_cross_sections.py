"""Independent consistency checks before using the supplementary 2D estimate."""
from pathlib import Path
import json,math
from cross_section_solver import solve
G=Path(__file__).resolve().parent;cases=[]
# The homogeneous inner geometry must give effective permittivity equal to Er.
r=solve(layer='inner',width=.1,gap=.1,step=.0025);assert abs(r['effective_er']-4.36)<1e-7;cases.append(dict(check='homogeneous permittivity',result=r))
# Mesh convergence is required; a mismatch is an unresolved solver issue, not a board failure.
old=json.load(open(G/'simulations/cross-section-screening.json'))['results'];base=next(x for x in old if x['case']=='selected_stackup_nominal_screen' and x['layer']=='inner' and x['width_mm']==.1 and x['edge_gap_mm']==.1);delta=abs(r['differential_Z_ohm']/base['differential_Z_ohm']-1);assert delta<.05,delta;cases[-1]['mesh_relative_change']=delta
r=solve(layer='outer',width=.1,gap=.1,step=.0025);base=next(x for x in old if x['case']=='selected_stackup_nominal_screen' and x['layer']=='outer' and x['width_mm']==.1 and x['edge_gap_mm']==.1);delta=abs(r['differential_Z_ohm']/base['differential_Z_ohm']-1);assert delta<.05,delta;cases.append(dict(check='outer mesh refinement',mesh_relative_change=delta,result=r))
# Report agreement with previously completed 3D reference coupons. Their zero-
# thickness geometry is deliberately matched, rather than treating them as this board.
for layer,expected in [('outer',68.8),('inner',59.34)]:
 r=next(x for x in old if x['case']=='old_openems_geometry_reference' and x['layer']==layer);d=abs(r['single_or_odd_Z_ohm']/expected-1);assert d<.06,d;cases.append(dict(check='matched old openEMS reference geometry',layer=layer,reference_Z_ohm=expected,relative_difference=d))
(G/'simulations/cross-section-validation.json').write_text(json.dumps(dict(result='PASS consistency checks',limitations='Not manufacturer calibration. Etch/trapezoid, actual mask/material tolerances and full routed coupling are not characterized.',checks=cases),indent=2)+'\n');print([(c['check'],c.get('mesh_relative_change',c.get('relative_difference'))) for c in cases])
