import os as _os
HERE = _os.path.dirname(_os.path.abspath(__file__)); FS = _os.path.dirname(HERE)
OUT = _os.environ.get('SITE_OUT', _os.path.join(HERE, 'out')); _os.makedirs(OUT, exist_ok=True)
import json, collections
import sys
F = _os.path.dirname(FS) + '/'
cu = json.load(open(F + 'local-fix/copper-g5-v0147.json'))
# argv[1]: published dist/index/circuit.json of abse/rk3566-lpddr4-module v0.1.47
pub = json.load(open(sys.argv[1]))
DX, DY = -16.5, 24.0
LAY = ['top', 'inner1', 'inner2', 'inner3', 'inner4', 'bottom']
nets = []; ni = {}
def N(n):
    if n not in ni: ni[n] = len(nets); nets.append(n)
    return ni[n]
r2 = lambda v: round(v, 2)
traces = []
for t in cu['traces']:
    pts = []
    for q in t['pts']: pts += [r2(q['x'] + DX), r2(q['y'] + DY)]
    traces.append([LAY.index(t['layer']), N(t['net']), t['w'], pts])
vias = [[r2(v['x'] + DX), r2(v['y'] + DY), v['d'], N(v.get('net') or '')] for v in cu['vias']]
sc_ = {x['source_component_id']: x['name'] for x in pub if x['type'] == 'source_component'}
cm_ = {x['pcb_component_id']: sc_.get(x['source_component_id']) for x in pub if x['type'] == 'pcb_component'}
nn_ = {x['source_net_id']: x['name'] for x in pub if x['type'] == 'source_net'}
spn_ = {}
for x in pub:
    if x['type'] == 'source_trace':
        n_ = [nn_[i] for i in x.get('connected_source_net_ids', []) if i in nn_]
        for q in x.get('connected_source_port_ids', []):
            if n_: spn_[q] = n_[0]
pk_ = {x['pcb_port_id']: spn_.get(x['source_port_id']) for x in pub if x['type'] == 'pcb_port'}
pd = []
for e in pub:
    if e['type'] != 'pcb_smtpad': continue
    if e['shape'] == 'circle': w = h = e['radius'] * 2
    else:
        w, h = e['width'], e['height']
        if round(e.get('ccw_rotation', 0)) % 180 == 90: w, h = h, w
    pd.append([r2(e['x']), r2(e['y']), round(w, 3), round(h, 3), 1 if e['shape'] == 'circle' else 0, 0 if e['layer'] == 'top' else 5, N(pk_.get(e.get('pcb_port_id')) or ''), cm_.get(e.get('pcb_component_id')) or ''])
sn = {e['source_net_id']: e['name'] for e in pub if e['type'] == 'source_net'}
pours = []
for e in pub:
    if e['type'] != 'pcb_copper_pour': continue
    b = e['brep_shape']
    rings = [b['outer_ring']] + b.get('inner_rings', [])
    pours.append([LAY.index(e['layer']), N(sn.get(e.get('source_net_id'), '')), [sum(([r2(v['x']), r2(v['y'])] for v in r['vertices']), []) for r in rings]])
holes = [[e['x'], e['y'], e.get('hole_diameter', e.get('diameter', 2))] for e in pub if e['type'] == 'pcb_hole']
# component boxes from pads
bb = collections.defaultdict(lambda: [1e9, 1e9, -1e9, -1e9, 0])
for p in pd:
    b = bb[p[7]]; b[0] = min(b[0], p[0] - p[2] / 2); b[1] = min(b[1], p[1] - p[3] / 2); b[2] = max(b[2], p[0] + p[2] / 2); b[3] = max(b[3], p[1] + p[3] / 2); b[4] = p[5]
comps = {k: [r2(x) for x in v[:4]] + [v[4]] for k, v in bb.items()}
json.dump(dict(w=40, h=55, layers=LAY, nets=nets, traces=traces, vias=vias, pads=pd, pours=pours, holes=holes, comps=comps), open(_os.path.join(OUT, 'board.json'), 'w'), separators=(',', ':'))
print(len(nets), len(traces), len(vias), len(pd), len(pours), holes)
