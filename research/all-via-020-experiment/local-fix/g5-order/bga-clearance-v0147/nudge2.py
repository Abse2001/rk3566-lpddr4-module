"""Clear the enlarged (0.25 mm) BGA pads by nudging copper a few hundredths of a mm.
Moves: interior trace vertices (top layer, near the BGAs), a trace end inside its own pad, and vias that box a
trace in (the via moves with every trace end attached to it, on every layer).
Every move is accepted only if nothing it touches gets closer to other-net copper than min(rule, before):
  copper 0.1 mm, via hole to other copper 0.2 mm, hole to hole 0.2 mm (all layers).
Topology, widths, layers, pads and pours never change.   usage: nudge2.py in.json out.json
"""
import json, sys, math, collections, os
import numpy as np
from shapely.geometry import Point, LineString, Polygon
from shapely.strtree import STRtree
from shapely import affinity

T_CU, T_HOLE, T_HH = 0.10, 0.20, 0.20
SOFT_PAD = 0.115
MAXD = 0.045        # trace vertex move limit
MAXV = 0.04         # via move limit
DBG = bool(os.environ.get('VDEBUG'))
COMPS = ('U1', 'U2', 'U4', 'U6')
LAYERS = ['top', 'inner1', 'inner2', 'inner3', 'inner4', 'bottom']

src, dst = sys.argv[1], sys.argv[2]
cj = json.load(open(src))
sc = {x['source_component_id']: x['name'] for x in cj if x['type'] == 'source_component'}
cm = {x['pcb_component_id']: sc.get(x['source_component_id']) for x in cj if x['type'] == 'pcb_component'}
nn = {x['source_net_id']: x['name'] for x in cj if x['type'] == 'source_net'}
kn = {x.get('subcircuit_connectivity_map_key'): x['name'] for x in cj if x['type'] == 'source_net'}
stn = {}; spn = {}
for x in cj:
    if x['type'] == 'source_trace':
        n = [nn[i] for i in x.get('connected_source_net_ids', []) if i in nn]
        n = n[0] if n else kn.get(x.get('subcircuit_connectivity_map_key'))
        stn[x['source_trace_id']] = n
        for p in x.get('connected_source_port_ids', []):
            if n: spn[p] = n
pk = {x['pcb_port_id']: spn.get(x['source_port_id']) for x in cj if x['type'] == 'pcb_port'}

# ---------- static-ish objects: pads, pours, vias, holes ----------
S = []
for ei, e in enumerate(cj):
    t = e['type']
    if t == 'pcb_via':
        n = kn.get(e.get('subcircuit_connectivity_map_key')) or stn.get(e.get('source_trace_id'))
        S.append(dict(core=Point(e['x'], e['y']), infl=e['outer_diameter'] / 2, hole=e['hole_diameter'] / 2, net=n, kind='via',
                      layers=set(e.get('layers') or LAYERS), comp=None, ei=ei))
    elif t == 'pcb_hole':
        d = e.get('hole_diameter') or max(e.get('hole_width', 0), e.get('hole_height', 0))
        S.append(dict(core=Point(e['x'], e['y']), infl=0, hole=d / 2, net=None, kind='npth', layers=set(), comp=None, ei=ei))
    elif t == 'pcb_plated_hole':
        raise SystemExit('plated holes not handled')
    elif t == 'pcb_smtpad':
        n = pk.get(e.get('pcb_port_id')); c = cm.get(e.get('pcb_component_id'))
        if e['shape'] == 'circle':
            core, infl = Point(e['x'], e['y']), e['radius']
        elif e['shape'] in ('rect', 'rotated_rect'):
            w, h = e['width'] / 2, e['height'] / 2
            core = Polygon([(e['x'] - w, e['y'] - h), (e['x'] + w, e['y'] - h), (e['x'] + w, e['y'] + h), (e['x'] - w, e['y'] + h)])
            if e['shape'] == 'rotated_rect': core = affinity.rotate(core, e.get('ccw_rotation', 0), origin=(e['x'], e['y']))
            infl = 0.0
        elif e['shape'] in ('pill', 'rotated_pill'):
            w, h = e['width'], e['height']; r = min(w, h) / 2
            if w >= h: core = LineString([(e['x'] - w / 2 + r, e['y']), (e['x'] + w / 2 - r, e['y'])])
            else: core = LineString([(e['x'], e['y'] - h / 2 + r), (e['x'], e['y'] + h / 2 - r)])
            if e['shape'] == 'rotated_pill': core = affinity.rotate(core, e.get('ccw_rotation', 0), origin=(e['x'], e['y']))
            infl = r
        else:
            raise SystemExit('unhandled pad shape ' + e['shape'])
        S.append(dict(core=core, infl=infl, net=n, kind='pad', layers={e['layer']}, comp=c, ei=ei))
    elif t == 'pcb_copper_pour':
        b = e['brep_shape']; b = json.loads(b) if isinstance(b, str) else b
        ring = lambda r: [(v['x'], v['y']) for v in r['vertices']]
        S.append(dict(core=Polygon(ring(b['outer_ring']), [ring(r) for r in b.get('inner_rings', [])]).buffer(0), infl=0.0,
                      net=nn.get(e.get('source_net_id')), kind='pour', layers={e['layer']}, comp=None, ei=ei))
stree = STRtree([o['core'] for o in S])

boxes = {}
for o in S:
    if o['kind'] == 'pad' and o['comp'] in COMPS:
        x, y = o['core'].centroid.x, o['core'].centroid.y
        b = boxes.setdefault(o['comp'], [x, y, x, y])
        b[0] = min(b[0], x); b[1] = min(b[1], y); b[2] = max(b[2], x); b[3] = max(b[3], y)
def in_roi(x, y, m=0.6):
    return any(b[0] - m <= x <= b[2] + m and b[1] - m <= y <= b[3] + m for b in boxes.values())

# ---------- traces (all layers) ----------
TR = {}
for i, e in enumerate(cj):
    if e['type'] == 'pcb_trace':
        TR[i] = dict(net=stn.get(e.get('source_trace_id')), w=e['route'][0]['width'], layer=e['route'][0]['layer'],
                     pts=[[p['x'], p['y']] for p in e['route']])
for t in TR.values():
    t['orig'] = [list(p) for p in t['pts']]; t['ins'] = [False] * len(t['pts']); t['padanch'] = [None] * len(t['pts'])
endpts = collections.defaultdict(list)
for t in TR.values(): endpts[(t['net'], t['layer'])] += [tuple(t['pts'][0]), tuple(t['pts'][-1])]
for i, t in TR.items():
    n = len(t['pts']); a = [True] * n
    if t['layer'] == 'top':
        for k, (x, y) in enumerate(t['pts']):
            if not in_roi(x, y): continue
            pt = Point(x, y); free = True; own_pad = None
            for j in stree.query(pt.buffer(0.4)):
                o = S[j]
                if o['net'] == t['net'] and t['layer'] in o['layers'] and o['kind'] in ('via', 'pad') and o['core'].distance(pt) <= o['infl'] + 1e-6:
                    if o['kind'] == 'via': free = False
                    else: own_pad = j
            shared = sum(1 for q in endpts[(t['net'], t['layer'])] if abs(q[0] - x) < 1e-4 and abs(q[1] - y) < 1e-4)
            if k in (0, n - 1):
                # a trace end on its own pad may slide inside that pad (only if no other trace shares the point)
                if free and own_pad is not None and shared <= 1: t['padanch'][k] = own_pad; a[k] = False
                continue
            if not free or own_pad is not None or shared: continue
            a[k] = False
        for k in range(n - 1):
            seg = LineString([t['pts'][k], t['pts'][k + 1]])
            for q in endpts[(t['net'], t['layer'])]:
                if seg.distance(Point(q)) < 1e-3 and list(q) != t['pts'][k] and list(q) != t['pts'][k + 1]:
                    a[k] = a[k + 1] = True; t['padanch'][k] = t['padanch'][k + 1] = None
    t['anch'] = a

def seg_geom(t, k):
    a, b = t['pts'][k], t['pts'][k + 1]
    return LineString([a, b]) if a != b else Point(a)

CELL = 0.5
grid = collections.defaultdict(set)
def cells(L, g, m=0.0):
    x0, y0, x1, y1 = g.bounds
    for cx in range(int(math.floor((x0 - m) / CELL)), int(math.floor((x1 + m) / CELL)) + 1):
        for cy in range(int(math.floor((y0 - m) / CELL)), int(math.floor((y1 + m) / CELL)) + 1):
            yield (L, cx, cy)
def grid_add(i, k):
    for c in cells(TR[i]['layer'], seg_geom(TR[i], k)): grid[c].add((i, k))
def grid_del(i, k):
    for c in cells(TR[i]['layer'], seg_geom(TR[i], k)): grid[c].discard((i, k))
for i, t in TR.items():
    for k in range(len(t['pts']) - 1): grid_add(i, k)

def gaps(i, k, R=0.35):
    """(gap, kind, key, rule) of segment (i,k) to other-net things on its layer + all holes"""
    t = TR[i]; g = seg_geom(t, k); hw = t['w'] / 2; L = t['layer']; out = []
    for j in stree.query(g.buffer(R + 0.35)):
        o = S[j]
        if o['net'] is not None and o['net'] == t['net']: continue
        dc = g.distance(o['core'])
        if L in o['layers']:
            d = dc - o['infl'] - hw
            if d < R: out.append((d, o['kind'], ('s', j), T_CU))
        if o['kind'] in ('via', 'npth'):
            d = dc - o['hole'] - hw
            if d < R + 0.1: out.append((d, 'hole', ('h', j), T_HOLE))
    seen = set()
    for c in cells(L, g, R):
        for (i2, k2) in grid[c]:
            if (i2, k2) in seen or i2 == i: continue
            seen.add((i2, k2)); t2 = TR[i2]
            if t2['net'] == t['net']: continue
            d = g.distance(seg_geom(t2, k2)) - hw - t2['w'] / 2
            if d < R: out.append((d, 'trace', ('t', i2, k2), T_CU))
    return out

def summary(gl):
    m = {'cu': 9.0, 'hole': 9.0}
    for d, kind, key, tg in gl:
        c = 'hole' if kind == 'hole' else 'cu'
        m[c] = min(m[c], d)
    return m

def cost(gl):
    c = 0.0
    for d, kind, key, tg in gl:
        s = T_HOLE if kind == 'hole' else (SOFT_PAD if kind in ('pad', 'via') else T_CU)
        if d < s: c += (s - d) ** 2 * (100 if d < tg else 1)
    return c

def itemmap(gl):
    m = {}
    for d, kind, key, tg in gl:
        k2 = (kind == 'hole',) + tuple(key)
        if d < m.get(k2, 9): m[k2] = d
    return m

def items_ok(gl, b):
    """every item keeps >= min(rule, its own gap before)"""
    for d, kind, key, tg in gl:
        rule = T_HOLE if kind == 'hole' else T_CU
        if d < min(rule, b.get((kind == 'hole',) + tuple(key), 9)) - 1e-6: return False
    return True

def ok_and_cost(i, segs, before):
    tot = 0.0
    for s in segs:
        gl = gaps(i, s)
        if not items_ok(gl, before[s]): return None
        tot += cost(gl)
    return tot

def set_pt(i, k, p):
    t = TR[i]; segs = [s for s in (k - 1, k) if 0 <= s < len(t['pts']) - 1]
    for s in segs: grid_del(i, s)
    t['pts'][k] = [p[0], p[1]]
    for s in segs: grid_add(i, s)

def pad_ok(j, p):
    o = S[j]; pt = Point(p)
    if o['core'].geom_type == 'Polygon': return o['core'].buffer(-0.03).contains(pt)
    return o['core'].distance(pt) <= 0.4 * o['infl']

def try_vertex(i, k):
    t = TR[i]
    if t['anch'][k]: return False
    segs = [s for s in (k - 1, k) if 0 <= s < len(t['pts']) - 1]
    gl = {s: gaps(i, s) for s in segs}; before = {s: itemmap(gl[s]) for s in segs}
    c0 = sum(cost(gl[s]) for s in segs)
    if c0 == 0: return False
    x0, y0 = t['pts'][k]; ox, oy = t['orig'][k]
    best = (c0 - 1e-9, None)
    for step, span in ((0.01, 4), (0.0025, 3)):
        cx, cy = (best[1] if best[1] else (x0, y0))
        for dx in range(-span, span + 1):
            for dy in range(-span, span + 1):
                if dx == dy == 0: continue
                nx, ny = cx + dx * step, cy + dy * step
                disp = math.hypot(nx - ox, ny - oy)
                if disp > MAXD: continue
                if t['padanch'][k] is not None and not pad_ok(t['padanch'][k], (nx, ny)): continue
                set_pt(i, k, (nx, ny)); c = ok_and_cost(i, segs, before); set_pt(i, k, (x0, y0))
                if c is None: continue
                c += 0.02 * disp ** 2
                if c < best[0]: best = (c, (nx, ny))
    if best[1] is None: return False
    set_pt(i, k, (round(best[1][0], 5), round(best[1][1], 5)))
    return True

def violations():
    out = []
    for i, t in TR.items():
        if t['layer'] != 'top': continue
        for k in range(len(t['pts']) - 1):
            a, b = t['pts'][k], t['pts'][k + 1]
            if not (in_roi(*a) or in_roi(*b)): continue
            for d, kind, key, tg in gaps(i, k, 0.12):
                if kind != 'hole' and d < T_CU - 1e-6: out.append((d, i, k, kind, key))
    return out

def insert_vertices(i, k, key):
    t = TR[i]; a, b = np.array(t['pts'][k]), np.array(t['pts'][k + 1])
    L = np.linalg.norm(b - a)
    if L < 0.12 or key[0] not in ('s', 't'): return False
    o = S[key[1]]['core'] if key[0] == 's' else seg_geom(TR[key[1]], key[2])
    seg = LineString([a, b]); s0 = seg.project(o.centroid if o.geom_type != 'Point' else o)
    cand = sorted({min(max(s, 0.05), L - 0.05) for s in (s0 - 0.17, s0, s0 + 0.17)})
    cand = [s for s in cand if 0.04 < s < L - 0.04]
    cand = [s for j, s in enumerate(cand) if j == 0 or s - cand[j - 1] > 0.03]
    if not cand: return False
    newp = [list(map(float, a + (b - a) * s / L)) for s in cand]
    for kk in range(k, len(t['pts']) - 1): grid_del(i, kk)
    t['pts'][k + 1:k + 1] = newp; t['orig'][k + 1:k + 1] = [list(p) for p in newp]
    t['anch'][k + 1:k + 1] = [False] * len(newp); t['ins'][k + 1:k + 1] = [True] * len(newp)
    t['padanch'][k + 1:k + 1] = [None] * len(newp)
    for kk in range(k, len(t['pts']) - 1): grid_add(i, kk)
    return True

# ---------- vias ----------
vattach = {}   # S index -> list of (trace i, vertex k) sitting inside the via
def via_attach(j):
    if j in vattach: return vattach[j]
    o = S[j]; c = o['core']; out = []
    for L in o['layers']:
        for cell in cells(L, c.buffer(o['infl'])):
            for (i, k) in grid[cell]:
                t = TR[i]
                if t['net'] != o['net']: continue
                for kk in (k, k + 1):
                    if Point(t['pts'][kk]).distance(c) <= o['infl'] + 1e-6 and (i, kk) not in out: out.append((i, kk))
    vattach[j] = out; return out

def overlap_depth(q, c, r):
    """how deep a disc (centre c, radius r) overlaps pad q"""
    if q['core'].geom_type == 'Polygon':
        inside = q['core'].contains(c); d = q['core'].exterior.distance(c)
        return r + d if inside else r - d
    return r + q['infl'] - q['core'].distance(c)
def via_movable(j):
    """False, or ('ok', [(pad index, overlap depth now)]) for the same-net pads the via must keep touching"""
    o = S[j]
    if o['kind'] != 'via': return False
    hosts = []
    for jj in stree.query(o['core'].buffer(0.6)):
        q = S[jj]
        if q['kind'] == 'pad' and q['net'] == o['net']:
            dep = overlap_depth(q, o['core'], o['infl'])
            if dep > 0: hosts.append((jj, dep))
    return ('ok', hosts)

def via_items(j):
    o = S[j]; c = o['core']; m = {}
    def put(k, d, rule):
        if d < m.get(k, (9, rule))[0]: m[k] = (d, rule)
    for jj in stree.query(c.buffer(1.2)):
        q = S[jj]
        if jj == j: continue
        dc = q['core'].distance(c)
        if q['kind'] in ('via', 'npth'): put(('hh', jj), dc - q['hole'] - o['hole'], T_HH)
        if q['net'] is not None and q['net'] == o['net']: continue
        if o['layers'] & q['layers']: put(('cu', jj), dc - q['infl'] - o['infl'], T_CU)
        if q['kind'] != 'npth': put(('hole', jj), dc - q['infl'] - o['hole'], T_HOLE)
        if q['kind'] in ('via', 'npth'): put(('rhole', jj), dc - q['hole'] - o['infl'], T_HOLE)
    for L in o['layers']:
        for cell in cells(L, c.buffer(o['infl']), 0.4):
            for (i, k) in grid[cell]:
                t = TR[i]
                if t['net'] == o['net']: continue
                dc = seg_geom(t, k).distance(c)
                put(('tcu', i, k), dc - t['w'] / 2 - o['infl'], T_CU); put(('thole', i, k), dc - t['w'] / 2 - o['hole'], T_HOLE)
    return m

def via_items_ok(new, before):
    return all(d >= min(rule, before.get(k, (9,))[0]) - 1e-6 for k, (d, rule) in new.items())

def via_metrics(j):
    o = S[j]; c = o['core']; m = {'cu': 9.0, 'hole': 9.0, 'hh': 9.0}
    for jj in stree.query(c.buffer(1.2)):
        q = S[jj]
        if jj == j: continue
        dc = q['core'].distance(c)
        if q['kind'] in ('via', 'npth'):
            m['hh'] = min(m['hh'], dc - q['hole'] - o['hole'])
        if q['net'] is not None and q['net'] == o['net']: continue
        if o['layers'] & q['layers']: m['cu'] = min(m['cu'], dc - q['infl'] - o['infl'])
        if q['kind'] != 'npth': m['hole'] = min(m['hole'], dc - q['infl'] - o['hole'])
    for L in o['layers']:
        for cell in cells(L, c.buffer(o['infl']), 0.4):
            for (i, k) in grid[cell]:
                t = TR[i]
                if t['net'] == o['net']: continue
                dc = seg_geom(t, k).distance(c)
                m['cu'] = min(m['cu'], dc - t['w'] / 2 - o['infl']); m['hole'] = min(m['hole'], dc - t['w'] / 2 - o['hole'])
    return m

def move_via(j, d):
    o = S[j]; c = o['core']; o['core'] = Point(c.x + d[0], c.y + d[1])
    for (i, k) in via_attach(j):
        p = TR[i]['pts'][k]; set_pt(i, k, (p[0] + d[0], p[1] + d[1]))

def try_via(j, away_from_seg):
    """move via j (and its attached trace ends) away from a boxed-in top segment"""
    o = S[j]; c0 = o['core']
    vm = via_movable(j)
    if not vm:
        if DBG: print('  via', j, 'not movable (at a same-net non-BGA pad or off-centre)')
        return False
    hosts = vm[1]
    att = via_attach(j)
    segs = sorted({(i, s) for (i, k) in att for s in (k - 1, k) if 0 <= s < len(TR[i]['pts']) - 1})
    bm = via_metrics(j); bi = via_items(j); bs = {(i, s): itemmap(gaps(i, s)) for (i, s) in segs}
    p = away_from_seg.interpolate(away_from_seg.project(c0))
    ux, uy = c0.x - p.x, c0.y - p.y; L = math.hypot(ux, uy) or 1; ux, uy = ux / L, uy / L
    o.setdefault('orig', (c0.x, c0.y))
    need = T_HOLE + 0.017 - (away_from_seg.distance(c0) - o['hole'])   # room so the trace can slide ~0.017 mm
    best = None
    for ang in (0, 20, -20, 40, -40, 60, -60):
        ca, sa = math.cos(math.radians(ang)), math.sin(math.radians(ang))
        dx, dy = ux * ca - uy * sa, ux * sa + uy * ca
        for mag in np.arange(0.005, MAXV + 1e-9, 0.0025):
            d = (dx * mag, dy * mag)
            nx, ny = c0.x + d[0], c0.y + d[1]
            if math.hypot(nx - o['orig'][0], ny - o['orig'][1]) > MAXV: break
            if any(overlap_depth(S[h], Point(nx, ny), o['infl']) < min(dep, 0.1) for h, dep in hosts): continue
            move_via(j, d)
            ok = True; m = via_metrics(j)
            if not via_items_ok(via_items(j), bi): ok = False
            if ok:
                for (i, s) in segs:
                    if not items_ok(gaps(i, s), bs[(i, s)]): ok = False; break
            if False:
                why = [k for k in ('cu', 'hole', 'hh') if m[k] < min({'cu': T_CU, 'hole': T_HOLE, 'hh': T_HH}[k], bm[k]) - 1e-6]
                segw = [(TR[i]['net'], TR[i]['layer'], s, round(summary(gaps(i, s))['cu'], 4), round(summary(gaps(i, s))['hole'], 4), bs[(i, s)]) for (i, s) in segs]
                print('  via', j, S[j]['net'], 'mag', mag, 'via fails', why, {k: (round(m[k], 4), round(bm[k], 4)) for k in m}, 'segs', segw)
            gain = away_from_seg.distance(o['core']) - away_from_seg.distance(c0)
            move_via(j, (-d[0], -d[1])); o['core'] = c0
            if ok and gain > 0:
                score = (gain >= need, -mag if gain >= need else gain)
                if best is None or score > best[0]: best = (score, d)
                if gain >= need: break
    if best is None: return False
    move_via(j, best[1])
    for (i, k) in att: TR[i]['orig'][k] = list(TR[i]['pts'][k])   # attached ends ride with the via
    return True

def opt_round(vs):
    targets = set()
    for d, i, k, kind, key in vs:
        targets |= {(i, k), (i, k + 1)}
        if key[0] == 't': targets |= {(key[1], key[2]), (key[1], key[2] + 1)}
    moved = 0
    for _ in range(3):
        for (i, k) in sorted(targets):
            if k < len(TR[i]['pts']) and try_vertex(i, k): moved += 1
    return moved

v0 = violations()
print('violations before:', len(v0), 'min', round(min(v[0] for v in v0), 4) if v0 else None, flush=True)
vias_moved = set()
for rnd in range(14):
    vs = violations()
    if not vs: break
    moved = opt_round(vs)
    vs2 = violations()
    print(f'round {rnd}: vertices moved {moved}, violations {len(vs2)}', flush=True)
    if not vs2: break
    if moved == 0 or rnd >= 2:
        # vias that box the stuck segments in (hole at the 0.2 mm limit on the far side)
        nv = 0
        for d, i, k, kind, key in sorted(vs2):
            g = seg_geom(TR[i], k)
            for gg, kk, kkey, tg in gaps(i, k, 0.2):
                if kk == 'hole' and gg < T_HOLE + 0.02 and kkey[1] not in vias_moved:
                    if try_via(kkey[1], g): vias_moved.add(kkey[1]); nv += 1
        ins = 0; done = set()
        if nv == 0:
            for d, i, k, kind, key in sorted(vs2):
                if i in done: continue
                if insert_vertices(i, k, key): ins += 1; done.add(i)
        print(f'   vias moved {nv}, traces split {ins}', flush=True)
        if nv == 0 and ins == 0 and moved == 0: break

for _ in range(2):
    m = 0
    for i, t in TR.items():
        if t['layer'] != 'top': continue
        for k in range(len(t['pts'])):
            if in_roi(*t['pts'][k]) and try_vertex(i, k): m += 1
    print('polish moved', m, flush=True)

vs = violations()
print('violations after:', len(vs))
for d, i, k, kind, key in sorted(vs)[:20]: print(f'  {d:.4f} {TR[i]["net"]} vs {kind} {S[key[1]]["comp"] if key[0]=="s" else ""}')

# ---------- write ----------
def colin(pts, a, b, c):
    (ax, ay), (bx, by), (cx, cy) = pts[a], pts[b], pts[c]
    return abs((bx - ax) * (cy - ay) - (by - ay) * (cx - ax)) < 1e-10
ntr = nmov = 0; maxd = 0
for i, t in TR.items():
    keep = list(range(len(t['pts'])))
    changed = True
    while changed:
        changed = False
        for j in range(1, len(keep) - 1):
            if t['ins'][keep[j]] and colin(t['pts'], keep[j - 1], keep[j], keep[j + 1]):
                keep.pop(j); changed = True; break
    e = cj[i]
    old = [[p['x'], p['y']] for p in e['route']]
    newpts = [t['pts'][k] for k in keep]
    if old == newpts: continue
    ntr += 1
    extra = {(round(p['x'], 6), round(p['y'], 6)): p for p in e['route']}
    proto = e['route'][0]; newr = []
    for (x, y) in newpts:
        sp = extra.get((round(x, 6), round(y, 6)))
        if sp is not None: newr.append(dict(sp)); continue
        q = {kk: vv for kk, vv in proto.items() if kk not in ('copper_pour_id', 'is_inside_copper_pour', 'start_pcb_port_id', 'end_pcb_port_id')}
        q['x'] = x; q['y'] = y; newr.append(q)
    # keep port ids on the end points
    for kk in ('start_pcb_port_id',):
        if kk in e['route'][0]: newr[0][kk] = e['route'][0][kk]
    for kk in ('end_pcb_port_id',):
        if kk in e['route'][-1]: newr[-1][kk] = e['route'][-1][kk]
    e['route'] = newr
    for k in keep:
        if not t['ins'][k]:
            d = math.hypot(t['pts'][k][0] - old[k][0], t['pts'][k][1] - old[k][1]) if k < len(old) and len(old) == len(t['pts']) else 0
for j in vias_moved:
    o = S[j]; e = cj[o['ei']]; e['x'], e['y'] = round(o['core'].x, 6), round(o['core'].y, 6)
vm = [math.hypot(S[j]['core'].x - S[j]['orig'][0], S[j]['core'].y - S[j]['orig'][1]) for j in vias_moved]
print(f'traces changed {ntr}, vias moved {len(vm)} (max {max(vm) if vm else 0:.4f} mm)')
json.dump(cj, open(dst, 'w'))
json.dump(sorted(cj[S[j]['ei']]['pcb_via_id'] for j in vias_moved), open(dst + '.vias.json', 'w'))
