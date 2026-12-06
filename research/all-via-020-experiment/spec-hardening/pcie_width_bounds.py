"""Sensitivity estimates, not guaranteed fabrication tolerances or signoff."""
from pathlib import Path
import json
from cross_section_solver import solve
G=Path(__file__).resolve().parent; rows=[]
for layer in ['outer','inner']:
 for width in [.15,.17,.19]:
  r=solve(layer=layer,width=width,step=.005); r['assumption']='Nominal dielectric; effective rectangular width sweep models possible etch sensitivity, not a guaranteed tolerance';rows.append(r);print(layer,width,r['single_or_odd_Z_ohm'],flush=True)
(G/'simulations/pcie-width-bounds.json').write_text(json.dumps(dict(classification='Screening only. Manufacturer impedance target 85 ohm differential +/-10%; uncoupled approximation is sum of single-ended values. No actual etch or laminate tolerance guaranteed.',results=rows),indent=2)+'\n')
