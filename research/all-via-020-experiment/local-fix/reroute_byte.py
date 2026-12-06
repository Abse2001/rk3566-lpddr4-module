"""Shorten long LPDDR4X data nets by sequential rip-up and reroute on a copy of the board.

python3 reroute_byte.py <in copper> <out copper> NET [NET ...]
Per net, options on the current board (other nets fixed, this net ripped up):
  top pad-to-pad (net vias removed), or pad -> existing via -> inner3/bottom -> existing via -> pad.
Takes the shortest option whose exact clearance slack (copper 0.10, holes 0.20) is >= 0 after optimisation,
only when it is shorter than the present route. Parts, pads and other nets do not move.
"""
import json, math, sys, itertools
sys.path.insert(0, '.'); import route1
from shapely.geometry import LineString
PADS = '../spec-hardening/github-handoff-final/pads.json'
W = 0.11
src, dst, NETS = sys.argv[1], sys.argv[2], sys.argv[3:]
cu = json.load(open(src)); P = json.load(open(PADS))
def plen(p): return sum(math.dist(p[i], p[i + 1]) for i in range(len(p) - 1))
def tl(t): return plen([(q['x'], q['y']) for q in t['pts']])
def netlen(n): return sum(tl(t) for t in cu['traces'] if t['net'] == n)

def leg(net, layer, A, B, drop_t, drop_v, res, pad):
    p = route1.route(cu, P, net, layer, W, A, B, drop_traces=drop_t, drop_vias=drop_v, res=res, pad=pad)
    if not p: return None
    cg, holes = route1.obstacles(cu, P, net, layer, drop_traces=drop_t, drop_vias=drop_v)
    p, s = route1.optimize(p, W, cg, holes, iters=3000)
    return (p, s) if s >= 0 else None

def options(n):
    pa = [p for p in P['pads'] if p['net'] == n and p['ref'] == 'U1'][0]; pb = [p for p in P['pads'] if p['net'] == n and p['ref'] == 'U2'][0]
    A = (pa['x'], pa['y']); B = (pb['x'], pb['y'])
    own_t = {i for i, t in enumerate(cu['traces']) if t['net'] == n}
    own_v = [i for i, v in enumerate(cu['vias']) if v['net'] == n]
    out = []
    r = leg(n, 'top', A, B, own_t, set(own_v), 0.01, 4.5)
    if r: out.append((plen(r[0]), [('top', r[0])], set(own_v)))
    if len(own_v) >= 2:
        vxy = lambda i: (cu['vias'][i]['x'], cu['vias'][i]['y'])
        va = min(own_v, key=lambda i: math.dist(vxy(i), A)); vb = min(own_v, key=lambda i: math.dist(vxy(i), B))
        if va != vb:
            drop_v = set(own_v) - {va, vb}
            s1 = leg(n, 'top', A, vxy(va), own_t, drop_v, 0.005, 0.8)
            s2 = leg(n, 'top', vxy(vb), B, own_t, drop_v, 0.005, 0.8)
            if s1 and s2:
                for L in ('inner3', 'bottom'):
                    m = leg(n, L, vxy(va), vxy(vb), own_t, drop_v, 0.01, 4.5)
                    if m: out.append((plen(s1[0]) + plen(m[0]) + plen(s2[0]), [('top', s1[0]), (L, m[0]), ('top', s2[0])], drop_v))
    return out

def apply(n, legs, drop_v):
    keep_t = [t for t in cu['traces'] if t['net'] != n]
    keep_v = [v for i, v in enumerate(cu['vias']) if i not in drop_v]
    for L, p in legs:
        if plen(p) > 1e-6:
            keep_t.append({'net': n, 'layer': L, 'w': W, 'pts': [{'x': round(x, 5), 'y': round(y, 5)} for x, y in p]})
    cu['traces'] = keep_t; cu['vias'] = keep_v

import os
ORIG = {n: ([t for t in cu['traces'] if t['net'] == n], [v for v in cu['vias'] if v['net'] == n]) for n in NETS}
if os.environ.get('RIPALL'):
    # nets that cannot be rerouted keep their old copper; those are fixed first, the rest are ripped and routed in order
    base = json.loads(json.dumps(cu)); keep_old = set()
    while True:
        cu.clear(); cu.update(json.loads(json.dumps(base)))
        cu['traces'] = [t for t in cu['traces'] if t['net'] not in NETS or t['net'] in keep_old]
        new_fail = None
        for n in NETS:
            if n in keep_old: continue
            opts = options(n)
            if not opts: new_fail = n; break
            best = min(opts, key=lambda o: o[0]); apply(n, best[1], best[2])
            print(f'  {n}: {sum(tl(t) for t in ORIG[n][0]):.2f} -> {best[0]:.2f} via', '/'.join(l for l, _ in best[1]), flush=True)
        if new_fail is None: break
        keep_old.add(new_fail); print('keep old copper:', sorted(keep_old), flush=True)
    print('rip-all done; kept old:', sorted(keep_old), flush=True)
    json.dump(cu, open(dst, 'w'))
for rnd in range(2):
    changed = False
    for n in NETS:
        now = netlen(n); opts = options(n)
        desc = [(round(L, 2), '/'.join(l for l, _ in g)) for L, g, _ in sorted(opts, key=lambda o: o[0])]
        best = min(opts, key=lambda o: o[0]) if opts else None
        if best and best[0] < now - 0.3:
            apply(n, best[1], best[2]); changed = True
            print(f'round {rnd} {n}: {now:.2f} -> {best[0]:.2f} mm via {desc[0][1]}  (options {desc})', flush=True)
        else:
            print(f'round {rnd} {n}: kept {now:.2f} mm (options {desc})', flush=True)
        json.dump(cu, open(dst, 'w'))
    if not changed: break
