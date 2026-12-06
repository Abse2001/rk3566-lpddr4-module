"""Replace a local series transition with one layer between existing vias.

No foreign copper or component changes. This is candidate generation only;
independent native DRC, pad continuity, drill and current checks remain required.
"""
from pathlib import Path
import json, os, sys, subprocess
from shapely.geometry import Point, LineString, box
from shapely.ops import unary_union

G = Path(__file__).resolve().parent
R = G.parents[2]
sys.path.insert(0, str(G.parent))
from geometry_inputs import load_pads

source, label, remove_id, trace_ids, start_id, end_id, layer = sys.argv[1:8]
C = G / source
P = G / label
P.mkdir(exist_ok=False)
c = json.load(open(C / 'copper.json'))
pd = load_pads(R, c)
vs = {v.get('_orig_via_index'): v for v in c['vias']}
old = None if remove_id == 'none' else vs[int(remove_id)]
net = old['net'] if old is not None else vs[int(start_id)]['net']
ids = {int(x) for x in trace_ids.split(',')}
removed = [t for t in c['traces'] if t.get('_orig_trace_index') in ids]
assert len(removed) == len(ids) and all(t['net'] == net for t in removed)
def anchor(value):
    if value == 'old':
        assert old is not None
        return {k: old[k] for k in ['net', 'x', 'y']}
    return vs[int(value)]
start, end = anchor(start_id), anchor(end_id)
assert start['net'] == end['net'] == net and old not in [start, end]
retained = [t for t in c['traces'] if t not in removed]
# An omitted pad branch must already have another physical contact.
for p in pd['pads']:
    if p['net'] != net:
        continue
    shape = (Point(p['x'], p['y']).buffer(p['w']/2, 64)
             if p['shape'] == 'circle' else
             box(p['x']-p['w']/2, p['y']-p['h']/2,
                 p['x']+p['w']/2, p['y']+p['h']/2))
    hit = any(t['layer'] == p['layer'] and
              LineString([(q['x'], q['y']) for q in t['pts']]).distance(shape)
              <= t['w']/2 + 1e-6 for t in removed)
    if not hit:
        continue
    other = [LineString([(q['x'], q['y']) for q in t['pts']]).buffer(t['w']/2)
             for t in retained if t['net'] == net and t['layer'] == p['layer']]
    other += [Point(v['x'], v['y']).buffer(v['d']/2, 32)
              for v in c['vias'] if v['net'] == net and v != old]
    assert unary_union(other).intersects(shape), ('unretained pad contact', p)
c['traces'] = retained
if old is not None:
    c['vias'].remove(old)
cp = P / 'copper.json'
cp.write_text(json.dumps(c) + '\n')
rp = P / 'routes.json'
rp.write_text(json.dumps(dict(nets={net: dict(segs=[], vias=[])})))
pp = dict(pd)
pp['pads'] = pd['pads'] + [dict(ref=f'LOCAL_{i}', names=['anchor'],
    net=net, layer=os.environ.get('BRIDGE_START_LAYER' if i == 0 else 'BRIDGE_END_LAYER', layer),
    shape='circle', w=.08, h=.08, x=v['x'], y=v['y'])
    for i, v in enumerate([start, end])]
pf = P / 'pads.json'
pf.write_text(json.dumps(pp))
width = os.environ.get('BRIDGE_WIDTH', '.1')
env = dict(os.environ, COPPER=str(cp.resolve()), ROUTES=str(rp.resolve()),
    LOCAL_PADS=str(pf.resolve()), LOCAL_TERMINALS='LOCAL_0,LOCAL_1',
    NETS=net, LAYERS=os.environ.get('BRIDGE_LAYERS', layer), W=width, NECK_W=width,
    LOCAL_GRID=os.environ.get('BRIDGE_GRID', '.025'), M='.003',
    MARGIN_BOX=os.environ.get('BRIDGE_MARGIN', '2'), HOLE_RULE='1',
    VIA_TARGET='0', ADJACENT_FAST_EXTRA=os.environ.get('BRIDGE_FAST_EXTRA', '.15'),
    PRESERVE_FAST_REFERENCES='1')
if os.environ.get('BRIDGE_AVOID_POWER'):
    env['POWER_PLANES_COST'] = str((C / 'planes.json').resolve())
if os.environ.get('BRIDGE_ALLOW_NEW_VIAS'):
    env.update(VIA_TARGET='', REUSE_EXISTING_VIAS='1', VIA_COST='5')
with (P / 'route.log').open('w') as f:
    result = subprocess.run([sys.executable, str(G / 'reroute_local_transition.py')],
                            env=env, stdout=f, stderr=subprocess.STDOUT)
rt = json.load(open(rp))['nets'][net]
success = result.returncode == 0 and bool(rt['segs']) and (not rt['vias'] or
          (bool(os.environ.get('BRIDGE_ALLOW_NEW_VIAS')) and len(rt['vias']) <= 4))
(P / 'change.json').write_text(json.dumps(dict(
    classification='Experimental bridge, not acceptance evidence', success=success,
    source_case=source, net=net, removed_via=old, removed_traces=removed,
    anchors=[start_id, end_id], layer=layer,
    width_mm=float(width), new_segments=rt['segs'], new_vias=rt['vias'],
    router_options={k:env[k] for k in ['LAYERS','VIA_TARGET','W','M','ADJACENT_FAST_EXTRA',
                   'PRESERVE_FAST_REFERENCES']},
    reuse_existing_vias=bool(env.get('REUSE_EXISTING_VIAS'))), indent=2)+'\n')
print(net, 'bridge routed:', success)
sys.exit(0 if success else 1)
