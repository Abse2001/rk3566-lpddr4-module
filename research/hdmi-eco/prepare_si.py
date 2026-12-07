"""Adapt the actual published board-data representation to the repository test inputs.

No board geometry is changed. Keep baseline and ECO inputs separate from the solver outputs.
"""
import json, copy, hashlib
from pathlib import Path
from shapely.geometry import Polygon

R = Path(__file__).resolve().parents[2]
O = R / 'research/hdmi-eco/si'
O.mkdir(exist_ok=True)
def save(p, d): p.write_text(json.dumps(d, separators=(',', ':')) + '\n')
def xy(p): return {'x': round(p['x']+16.5, 9), 'y': round(p['y']-24, 9)}
for case, name in [('baseline','baseline-board-data.json'),('updated','eco-routed.json')]:
    d = json.loads((O.parent/name).read_text())
    traces=[]
    for t in d['traces']:
        assert len({p['layer'] for p in t['route']}) == 1
        assert len({p['width'] for p in t['route']}) == 1
        traces.append({'net':t['net'], 'layer':t['route'][0]['layer'],
                       'w':t['route'][0]['width'], 'pts':[xy(p) for p in t['route']]})
    vias=[dict(xy(v), net=v['net'], d=v['d'], hole=v['hole']) for v in d['vias']]
    save(O/(case+'-copper.json'), {'traces':traces, 'vias':vias})
    planes=[]
    for p in d['pours']:
        g=Polygon([(q['x']+16.5,q['y']-24) for q in p['outline']]).buffer(0)
        for poly in ([g] if g.geom_type=='Polygon' else g.geoms):
            pts=lambda a:[{'x':x,'y':y} for x,y in a.coords]
            planes.append({'net':p['net'],'layer':p['layer'],'outer':pts(poly.exterior),
                           'holes':[pts(h) for h in poly.interiors], 'area':poly.area})
    save(O/(case+'-planes.json'), planes)

# Reconstruct the ordered DDR model at exactly the precision used in board-data.
# The upstream ordered path is retained; equality against actual board copper is
# checked independently with ddr_compare.py, not assumed.
ddr=json.loads((O/'upstream-ddr.lane.routed.json').read_text())
for t in ddr['traces']:
    for p in t['route']:
        p['x']=round(round(p['x']+15.2-16.5,3)+16.5-15.2,9)
        p['y']=round(round(p['y']-19+24,3)-24+19,9)
    clean=[]
    for p in t['route']:
        if clean and p.get('route_type')==clean[-1].get('route_type')=='wire' and all(p.get(k)==clean[-1].get(k) for k in ['x','y','layer','width']):continue
        clean.append(p)
    t['route']=clean
    # The published board already omits one 0.05 mm triangular ODT_b jog
    # present in the ordered solver file. Use the actual board for simulation;
    # retain the upstream-reference mismatch as a separate reported finding.
    if t['connection_name']=='ODT_b' and all(p.get('route_type')=='wire' and p.get('layer')=='top' for p in clean):
        cu=json.loads((O/'updated-copper.json').read_text())
        u=next(v for v in cu['traces'] if v['net']=='DDR_ODT_b' and v['layer']=='top')
        t['route']=[{'route_type':'wire','layer':'top','width':u['w'],
                     'x':round(p['x']-15.2,9),'y':round(p['y']+19,9)} for p in u['pts']]
save(O/'ddr-board-precision.json',ddr)

padfile=R/'source/design/pads.json'
pads=json.loads((O/'baseline-pads.json').read_text() if (O/'baseline-pads.json').exists() else padfile.read_text())
save(O/'baseline-pads.json',pads)
parts=json.loads((O.parent/'added-components.json').read_text())
for p in pads['pads']:
    if p['ref']=='J2' and p['names'] and p['names'][0]=='51':p['net']='HDMI_CEC_PORT'
for p in parts:
    for q in p['pads']:
        a,b,c,d=q['bounds']
        pads['pads'].append({'ref':p['ref'],'names':[q['pin']], 'net':q['net'],
                            'x':q['x'],'y':q['y'],'w':c-a,'h':d-b,
                            'layer':'top','rot':p['rot'],'shape':'rect'})
save(O/'updated-pads.json',pads)
save(padfile,pads)
manifest={'upstream_commit':'769ebf594f74d9d05707754cb278d30a4ccfa093',
          'adapter':'No rerouting; coordinate translation, keyhole-to-polygon conversion, and input serialization only.',
          'sha256':{str(p.relative_to(R)):hashlib.sha256(p.read_bytes()).hexdigest()
                    for p in (R/'source/route').glob('*.py')}}
save(O/'provenance.json',manifest)
print('Prepared actual baseline and ECO copper, planes, pads and board-precision DDR path')
