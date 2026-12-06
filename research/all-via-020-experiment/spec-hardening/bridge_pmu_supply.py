"""Local PMU power bridge trial using an existing destination transition.

Preserve the original 0.3 mm width and all foreign copper. Never accept the
router output without independent continuity, physical drill and power checks.
"""
from pathlib import Path
import json, os, sys, subprocess
from shapely.geometry import Point, LineString, box

G = Path(__file__).resolve().parent
R = G.parents[2]
sys.path.insert(0, str(G.parent))
from geometry_inputs import load_pads

C = G / 'pmic-redundant-checked'
P = G / os.environ.get('ROUTE_CASE', 'pmu-bottom-bridge')
P.mkdir(exist_ok=False)
c = json.load(open(C / 'copper.json'))
pd = load_pads(R, c)
net = 'VCCA1V8_PMU'
traces = {t.get('_orig_trace_index'): t for t in c['traces']}
vias = {v.get('_orig_via_index'): v for v in c['vias']}
removed = [traces[i] for i in [1356, 1357]]
start = removed[0]['pts'][0]
end = vias[338]
for t in removed:
    line = LineString([(p['x'], p['y']) for p in t['pts']])
    for p in pd['pads']:
        if p['net'] != net or p['layer'] != t['layer']:
            continue
        shape = (Point(p['x'], p['y']).buffer(p['w']/2, 64)
                 if p['shape'] == 'circle' else
                 box(p['x']-p['w']/2, p['y']-p['h']/2,
                     p['x']+p['w']/2, p['y']+p['h']/2))
        assert line.distance(shape) > t['w']/2 + 1e-6, ('pad on removed section', p)
    contacts = [v.get('_orig_via_index') for v in c['vias']
                if v['net'] == net and line.distance(Point(v['x'], v['y']))
                <= t['w']/2 + v['d']/2 + 1e-6]
    assert set(contacts) <= {338, 1224}, contacts
c['traces'] = [t for t in c['traces'] if t not in removed]
c['vias'].remove(vias[1224])
cp = P / 'copper.json'
cp.write_text(json.dumps(c) + '\n')
rp = P / 'routes.json'
rp.write_text(json.dumps(dict(nets={net: dict(segs=[], vias=[])})))
layer = 'bottom'
pp = dict(pd)
pp['pads'] = pd['pads'] + [dict(ref=f'LOCAL_{i}', names=['anchor'],
    net=net, layer=layer, shape='circle', w=.08, h=.08, x=v['x'], y=v['y'])
    for i, v in enumerate([start, end])]
pf = P / 'pads.json'
pf.write_text(json.dumps(pp))
env = dict(os.environ, COPPER=str(cp.resolve()), ROUTES=str(rp.resolve()),
    LOCAL_PADS=str(pf.resolve()), LOCAL_TERMINALS='LOCAL_0,LOCAL_1',
    NETS=net, LAYERS=layer, W='.3', NECK_W='.3', LOCAL_GRID='.025',
    M='.0005', MARGIN_BOX='3', HOLE_RULE='1', VIA_TARGET='0',
    ADJACENT_FAST_EXTRA='.15')
with (P / 'route.log').open('w') as f:
    result = subprocess.run([sys.executable, str(G / 'reroute_local_transition.py')],
                            env=env, stdout=f, stderr=subprocess.STDOUT)
rt = json.load(open(rp))['nets'][net]
success = result.returncode == 0 and bool(rt['segs']) and not rt['vias']
(P / 'change.json').write_text(json.dumps(dict(
    classification='Experimental bridge, not acceptance evidence', success=success,
    removed_via=vias[1224], removed_traces=removed, retained_destination_via=338,
    start=start, end=end, width_mm=.3, new_segments=rt['segs']), indent=2)+'\n')
print('PMU bridge routed:', success)
sys.exit(0 if success else 1)
