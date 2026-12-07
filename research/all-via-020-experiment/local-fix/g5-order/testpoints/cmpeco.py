import sys,json
sys.path.insert(0,'/tmp/claude-0/-home-user/b9d79f2d-030e-532c-84b5-c3a79e3230d3/scratchpad/tp'); from geom2 import geom
from shapely.geometry import Point
O='../tp/exp-base/'; N='../tp/exp-eco/'
info=json.load(open('../tp/eco.circuit.json.info.json'))
vias=info['vias']
for f in ['F_Cu.gbr','In1_Cu.gbr','In2_Cu.gbr','In3_Cu.gbr','In4_Cu.gbr','B_Cu.gbr','F_Mask.gbr','B_Mask.gbr','F_Paste.gbr','B_Paste.gbr']:
    a=geom(O+f); b=geom(N+f)
    removed=a.difference(b); added=b.difference(a)
    # removed copper must lie entirely inside antipad circles (r 0.4) around new vias
    zone=None
    for x,y,n in vias:
        c=Point(x,y).buffer(0.45,32); zone=c if zone is None else zone.union(c)
    outside=removed.difference(zone)
    print(f'{f:12s} added {added.area:8.4f} mm2  removed {removed.area:7.4f} mm2  removed outside antipads {outside.area:.6f}')
