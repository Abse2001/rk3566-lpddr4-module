# Escape capacity of a BGA field: how many DDR balls can leave the field at once on the signal layers.
# Single-commodity flow on a 0.2 mm track grid (trace 0.1 + clearance 0.1), 3 layers, with via sites,
# via-in-pad, via/trace/pad clearances, and a fixed via-in-pad under every power/ground ball.
# Usage: python3 capacity.py <srj.json.gz> <component> [margin] [pitch] [grid-offset-x] [grid-offset-y] [--nopwr]
import json, gzip, sys, math, collections
import numpy as np
from scipy.optimize import milp, LinearConstraint, Bounds
from scipy.sparse import coo_matrix
args = [a for a in sys.argv[1:] if not a.startswith("--")]
flags = [a for a in sys.argv[1:] if a.startswith("--")]
path, comp = args[0], args[1]
margin = float(args[2]) if len(args) > 2 else 0.6
P = float(args[3]) if len(args) > 3 else 0.2
ox = float(args[4]) if len(args) > 4 else 0.0
oy = float(args[5]) if len(args) > 5 else 0.0
d = json.load(gzip.open(path))
TW, CL, VIA = d["minTraceWidth"], float(dict(a.split("=") for a in sys.argv[1:] if a.startswith("--gap=")).get("--gap", 0.1)), d["minViaPadDiameter"]
L = ["top", "mid", "bot"]
pads = [o for o in d["obstacles"] if o.get("componentId") == comp]
_only = dict(a.split("=", 1) for a in flags if "=" in a).get("--only")
ONLY = set(json.load(open(_only))) if _only else None
sig = {}
for c in d["connections"]:
    if len(c["pointsToConnect"]) == 2:
        for p in c["pointsToConnect"]:
            if p["pointId"].startswith(comp + ".") and (not ONLY or c["name"] in ONLY): sig[(round(p["x"], 4), round(p["y"], 4))] = c["name"]
balls = []  # (x, y, r, net or None, isSignal)
for o in pads:
    x, y = o["center"]["x"], o["center"]["y"]
    k = (round(x, 4), round(y, 4))
    balls.append((x, y, o["width"] / 2, sig.get(k), k in sig, (o.get("connectedTo") or [None])[0]))
xs = [b[0] for b in balls]; ys = [b[1] for b in balls]
x0, x1, y0, y1 = min(xs) - margin, max(xs) + margin, min(ys) - margin, max(ys) + margin
_crop = dict(a.split("=") for a in flags if "=" in a).get("--crop")
if _crop: x0, x1, y0, y1 = [float(v) for v in _crop.split(",")]
# grid
gx = np.arange(math.floor((x0 - ox) / P) * P + ox, x1 + P, P)
gy = np.arange(math.floor((y0 - oy) / P) * P + oy, y1 + P, P)
NX, NY = len(gx), len(gy)
bx = np.array([b[0] for b in balls]); by = np.array([b[1] for b in balls]); br = np.array([b[2] for b in balls])
pwr = [i for i, b in enumerate(balls) if not b[4] and b[5] is not None and not str(b[5]).startswith(comp + ".") and "--nopwr" not in flags and not any(a.startswith("--pre=") for a in flags)]
def near(x, y, rad, idx=None):
    ii = range(len(balls)) if idx is None else idx
    return [i for i in ii if (bx[i] - x) ** 2 + (by[i] - y) ** 2 < rad[i] ** 2 if isinstance(rad, np.ndarray)] if False else None
# node classes per layer
blocked = np.zeros((3, NX, NY), bool)
XX, YY = np.meshgrid(gx, gy, indexing="ij")
for i, b in enumerate(balls):
    dd = np.hypot(XX - b[0], YY - b[1])
    blocked[0] |= dd < b[2] + CL + TW / 2 - 1e-9
    if i in pwr:  # power/ground via in pad: blocks all layers
        for l in (1, 2): blocked[l] |= dd < VIA / 2 + CL + TW / 2 - 1e-9
LMAP = {"top": 0, "inner3": 1, "bottom": 2}
others = [o for o in d["obstacles"] if o.get("componentId") != comp and x0 - 1 < o["center"]["x"] < x1 + 1 and y0 - 1 < o["center"]["y"] < y1 + 1]
def odist(o, X, Y):  # distance from points to the obstacle's copper (rect or circle)
    cx, cy, w, h = o["center"]["x"], o["center"]["y"], o["width"], o["height"]
    if o.get("shape") == "circle": return np.maximum(np.hypot(X - cx, Y - cy) - w / 2, 0)
    dx = np.maximum(np.abs(X - cx) - w / 2, 0); dy = np.maximum(np.abs(Y - cy) - h / 2, 0)
    return np.hypot(dx, dy)
viablock = np.zeros((NX, NY), bool)
for o in others:
    dd = odist(o, XX, YY)
    for ln in o["layers"]:
        if ln in LMAP: blocked[LMAP[ln]] |= dd < CL + TW / 2 - 1e-9
    viablock |= dd < CL + VIA / 2 - 1e-9
print("other parts' pads in the region:", len(others), flush=True)
pre_vias = []
_pre = dict(a.split("=", 1) for a in flags if "=" in a).get("--pre")
if _pre:
    # copper the pipeline places before the DDR stage (power/ground vias and their wiring)
    nv_, nw_ = 0, 0
    for t in json.load(open(_pre)):
        r = t["route"]
        for p in r:
            if p["route_type"] == "via" and x0 - 1 < p["x"] < x1 + 1 and y0 - 1 < p["y"] < y1 + 1:
                dd = np.hypot(XX - p["x"], YY - p["y"]) - p.get("via_diameter", VIA) / 2
                STACK = ["top", "inner1", "inner2", "inner3", "inner4", "bottom"]
                a_, b_ = sorted((STACK.index(p["from_layer"]), STACK.index(p["to_layer"])))
                for l, name in enumerate(["top", "inner3", "bottom"]):
                    if a_ <= STACK.index(name) <= b_: blocked[l] |= dd < CL + TW / 2 - 1e-9
                viablock |= dd < CL + VIA / 2 - 1e-9; nv_ += 1
                pre_vias.append((p["x"], p["y"], p.get("via_diameter", VIA) / 2))
        for a, b in zip(r, r[1:]):
            if a["route_type"] != "wire" or b["route_type"] != "wire" or a["layer"] != b["layer"] or a["layer"] not in LMAP: continue
            if max(a["x"], b["x"]) < x0 - 1 or min(a["x"], b["x"]) > x1 + 1 or max(a["y"], b["y"]) < y0 - 1 or min(a["y"], b["y"]) > y1 + 1: continue
            vx, vy = b["x"] - a["x"], b["y"] - a["y"]; L2 = vx * vx + vy * vy or 1e-12
            tt = np.clip(((XX - a["x"]) * vx + (YY - a["y"]) * vy) / L2, 0, 1)
            dd = np.hypot(XX - a["x"] - tt * vx, YY - a["y"] - tt * vy) - a.get("width", 0.1) / 2
            blocked[LMAP[a["layer"]]] |= dd < CL + TW / 2 - 1e-9
            viablock |= dd < CL + VIA / 2 - 1e-9; nw_ += 1
    print("pre-placed copper: vias", nv_, "wire segments", nw_, flush=True)
inside = (XX > min(xs) - 0.05) & (XX < max(xs) + 0.05) & (YY > min(ys) - 0.05) & (YY < max(ys) + 0.05)
# variables
var = []  # kinds
def nv(kind, integ=False):
    var.append(integ); return len(var) - 1
edges = []  # (u, v, var) u/v node ids
nodes = {}
def node(key):
    if key not in nodes: nodes[key] = len(nodes)
    return nodes[key]
SRC, SNK = node("S"), node("T")
# grid edges (4-neighbour, both directions)
for l in range(3):
    for i in range(NX):
        for j in range(NY):
            if blocked[l, i, j]: continue
            for di, dj in ((1, 0), (0, 1)):
                a, b2 = i + di, j + dj
                if a < NX and b2 < NY and not blocked[l, a, b2]:
                    u, v = node(("g", l, i, j)), node(("g", l, a, b2))
                    edges.append((u, v, nv("e"))); edges.append((v, u, nv("e")))
            sides = dict(a.split("=") for a in flags if "=" in a).get("--sides", "left,right,top,bottom").split(",")
            if (i == 0 and "left" in sides) or (i == NX - 1 and "right" in sides) or (j == 0 and "bottom" in sides) or (j == NY - 1 and "top" in sides):
                edges.append((node(("g", l, i, j)), SNK, nv("e")))
def gnear(x, y, rad):
    i0, i1 = max(0, int((x - rad - gx[0]) / P)), min(NX - 1, int((x + rad - gx[0]) / P) + 1)
    j0, j1 = max(0, int((y - rad - gy[0]) / P)), min(NY - 1, int((y + rad - gy[0]) / P) + 1)
    return [(i, j) for i in range(i0, i1 + 1) for j in range(j0, j1 + 1) if math.hypot(gx[i] - x, gy[j] - y) < rad]
# grid via sites: clear of every pad by via/2 + CL + pad r, and of power vias by VIA + CL
vias = {}
pwrxy = [(balls[i][0], balls[i][1]) for i in pwr]
for i in range(NX):
    for j in range(NY):
        x, y = gx[i], gy[j]
        if any(blocked[l, i, j] for l in (1, 2)) or viablock[i, j]: continue
        dd = np.hypot(bx - x, by - y)
        if (dd < br + CL + VIA / 2).any(): continue
        vias[(i, j)] = nv("v", True)
rows_vp = []
viaedge = collections.defaultdict(list)  # (l,i,j) -> via edge vars at that layer
for (i, j), vv in vias.items():
    vn = node(("v", i, j))
    for l in range(3):
        for di, dj in ((1, 1), (1, -1), (-1, 1), (-1, -1), (2, 0), (-2, 0), (0, 2), (0, -2)):
            a, b2 = i + di, j + dj
            if 0 <= a < NX and 0 <= b2 < NY and not blocked[l, a, b2]:
                g = node(("g", l, a, b2))
                e1, e2 = nv("e"), nv("e")
                edges.append((g, vn, e1)); edges.append((vn, g, e2))
                viaedge[(l, i, j)] += [e1, e2]
    # via flow <= v
    ins = [e for (u, v, e) in edges if v == vn]
# ball nodes
ballvia = {}
for bi, b in enumerate(balls):
    if not b[4]: continue
    bn = node(("b", bi, 0))
    edges.append((SRC, bn, nv("e")))
    for l in range(3):
        if l > 0:
            if any(odist(o, np.array(b[0]), np.array(b[1])) < CL + VIA / 2 for o in others): break
            if any(math.hypot(px - b[0], py - b[1]) < pr + CL + VIA / 2 - 1e-9 for (px, py, pr) in pre_vias): break  # pre-placed via too close
            ballvia[bi] = ballvia.get(bi) or nv("vp", True)
            bl = node(("b", bi, l)); e = nv("e"); edges.append((node(("b", bi, 0)), bl, e))
            rows_vp.append(({e: 1, ballvia[bi]: -1}, -np.inf, 0))
        else: bl = bn
        # stubs: grid nodes within reach of the ball centre on this layer (own copper)
        reach = b[2] + CL + TW / 2 + 0.06 if l == 0 else VIA / 2 + CL + TW / 2 + 0.06
        for (i, j) in gnear(b[0], b[1], reach):
            if l == 0:
                dd = np.hypot(bx - gx[i], by - gy[j]); dd[bi] = 99
                if (dd < br + CL + TW / 2 - 1e-9).any(): continue
            elif blocked[l, i, j] or math.hypot(gx[i] - b[0], gy[j] - b[1]) < VIA / 2 + CL + TW / 2: continue
            edges.append((bl, node(("g", l, i, j)), nv("e")))
nvar = len(var)
# flow conservation
inflow = collections.defaultdict(list); outflow = collections.defaultdict(list)
for (u, v, e) in edges: outflow[u].append(e); inflow[v].append(e)
rows = list(rows_vp); cons_rows = []
for n in nodes.values():
    if n in (SRC, SNK): continue
    c = {}
    for e in inflow[n]: c[e] = c.get(e, 0) + 1
    for e in outflow[n]: c[e] = c.get(e, 0) - 1
    rows.append((c, 0, 0)); cons_rows.append(len(rows) - 1)
    if n not in (SRC, SNK): rows.append(({e: 1 for e in inflow[n]}, 0, 1))  # node capacity 1
for (i, j), vv in vias.items():
    vn = nodes[("v", i, j)]
    rows.append(({**{e: 1 for e in inflow[vn]}, vv: -1}, -np.inf, 0))
    for l in range(3):
        # the via takes its own node and its 4 neighbours on every layer (its trace leaves from the next ring)
        for di, dj in ((0, 0), (1, 0), (-1, 0), (0, 1), (0, -1)):
            g = nodes.get(("g", l, i + di, j + dj))
            if g is not None and inflow[g]: rows.append(({**{e: 1 for e in inflow[g]}, vv: 1}, -np.inf, 1))
    # via-via clearance
    for di in (-1, 0, 1):
        for dj in (-1, 0, 1):
            if (di, dj) > (0, 0) and (i + di, j + dj) in vias: rows.append(({vv: 1, vias[(i + di, j + dj)]: 1}, -np.inf, 1))
# via in pad (signal balls): clearance on mid/bot to grid nodes and to grid vias
for bi, vp in ballvia.items():
    b = balls[bi]
    own = set()
    for l in (1, 2):
        for e in outflow[nodes[("b", bi, l)]]: own.add(e)
        for (i, j) in gnear(b[0], b[1], VIA / 2 + CL + TW / 2):
            g = nodes.get(("g", l, i, j))
            if g is not None and inflow[g]: rows.append(({**{e: 1 for e in inflow[g]}, vp: 1}, -np.inf, 1))
    for (i, j) in gnear(b[0], b[1], VIA + CL):
        if (i, j) in vias: rows.append(({vp: 1, vias[(i, j)]: 1}, -np.inf, 1))
src_out = outflow[SRC]
F = dict(a.split("=", 1) for a in flags if "=" in a)
lenw = float(F.get("--lencost", 0))
ecost = {}
if lenw:
    # wire length: each grid step costs lenw (so escapes take the short way out)
    for (u, v, e) in edges:
        if u not in (SRC, SNK) and v not in (SRC, SNK): ecost[e] = lenw
if "--layers" in F:
    # one commodity per exit layer: a ball may only leave on the layer its net is planned on
    want = json.load(open(F["--layers"]))
    K = 3
    isedge = [not isint for isint in var]
    copy = {}
    newvar = []
    for k0, isint in enumerate(var):
        if isint: copy[k0] = [len(newvar)]; newvar.append(True)
        else: copy[k0] = [len(newvar) + q for q in range(K)]; newvar += [False] * K
    ub = np.ones(len(newvar))
    inv_nodes = {v2: k2 for k2, v2 in nodes.items()}
    for (u, v, e) in edges:
        if v == SNK:
            l = inv_nodes[u][1]
            for q in range(K):
                if q != l: ub[copy[e][q]] = 0
        if u == SRC:
            bi = inv_nodes[v][1]; net = balls[bi][3]
            if net in want:
                for q in range(K):
                    if q != ["top", "inner3", "bottom"].index(want[net]): ub[copy[e][q]] = 0
    cons = set(cons_rows); rows2 = []
    for ri, (c, lo_, hi_) in enumerate(rows):
        if ri in cons:
            for q in range(K): rows2.append(({copy[e][q]: w for e, w in c.items()}, lo_, hi_))
        else:
            c2 = {}
            for e, w in c.items():
                for x in copy[e]: c2[x] = c2.get(x, 0) + w
            rows2.append((c2, lo_, hi_))
    rows = rows2
    src_out = [x for e in src_out for x in copy[e]]
    ecost = {x: w for e, w in ecost.items() for x in copy[e]}
    outflow = {n: [x for e in es for x in copy[e]] for n, es in outflow.items()}
    edges = [(u, v, x) for (u, v, e) in edges for x in copy[e]]
    vias = {ij: copy[vv][0] for ij, vv in vias.items()}
    ballvia = {bi: copy[vp][0] for bi, vp in ballvia.items()}
    var = newvar; nvar = len(var)
else:
    ub = np.ones(nvar)
A = coo_matrix(([v for (c, lo, hi) in rows for v in c.values()],
                ([k for k, (c, lo, hi) in enumerate(rows) for _ in c], [e for (c, lo, hi) in rows for e in c])), shape=(len(rows), nvar))
lo = np.array([r[1] for r in rows], float); hi = np.array([r[2] for r in rows], float)
cost = np.zeros(nvar); cost[src_out] = -1
for e, w in ecost.items(): cost[e] += w
# tiny cost on vias so the answer prefers fewer vias
for k, isint in enumerate(var):
    if isint: cost[k] = float(F.get("--viacost", 1e-3))
nsig = len(src_out)
print(f"{comp}: {len(balls)} balls, {nsig} signal, {len(pwr)} power/ground vias, grid {NX}x{NY}x3 pitch {P} offset ({ox},{oy}), {nvar} vars, {len(rows)} rows, {len(vias)} via sites", flush=True)
if "--dive" in flags:
    from scipy.optimize import linprog
    import time
    isv = np.array(var, bool); lb = np.zeros(nvar); ub = np.ones(nvar); Acsr = A.tocsr()
    Aub = np.vstack if False else None
    # inequality form for linprog: lo <= Ax <= hi
    from scipy.sparse import vstack
    eq = np.isfinite(lo) & (lo == hi)
    up = ~eq & np.isfinite(hi); dn = ~eq & np.isfinite(lo)
    A_ub = vstack([Acsr[up], -Acsr[dn]]).tocsr(); b_ub = np.concatenate([hi[up], -lo[dn]])
    A_eq = Acsr[eq]; b_eq = lo[eq]
    t0 = time.time()
    target = None; last = None
    for it in range(400):
        lp = linprog(cost, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq, bounds=list(zip(lb, ub)), method="highs")
        flow = sum(lp.x[e] for e in src_out) if lp.status == 0 else -1
        if target is None: target = flow
        if flow < target - 1e-3 and last is not None:
            # that choice cost capacity: undo it and forbid the via instead
            for k in last: lb[k] = 0
            ub[last[0]] = 0
            print(f"dive {it}: flow fell to {flow:.3f}; via {last[0]} forbidden instead", flush=True)
            last = None
            continue
        fr = [k for k in np.where(isv & (lb < ub))[0] if 1e-6 < lp.x[k] < 1 - 1e-6]
        print(f"dive {it}: flow {flow:.3f} fractional vias {len(fr)} fixed {int((isv & (lb == 1)).sum())} forbidden {int((isv & (ub == 0)).sum())} t {time.time()-t0:.0f}s", flush=True)
        if not fr: break
        top = sorted(fr, key=lambda k: -lp.x[k])
        last = [top[0]]
        lb[top[0]] = 1
        best_lp = lp
    lp = best_lp if lp.status != 0 else lp
    for k in np.where(isv)[0]: lb[k] = ub[k] = round(lp.x[k])
    res = milp(cost, constraints=LinearConstraint(Acsr, lo, hi), integrality=np.ones(nvar, int), bounds=Bounds(lb, ub), options={"time_limit": 900.0, "disp": False})
    flags = [f for f in flags if f != "--integral"]
else:
  res = milp(cost, constraints=LinearConstraint(A.tocsr(), lo, hi), integrality=np.array(var, int), bounds=Bounds(np.zeros(nvar), ub),
           options={"time_limit": float(dict(a.split("=") for a in flags if "=" in a).get("--time", 600)), "disp": False})
print("status", res.status, res.message)
if res.x is not None and "--integral" in flags:
    lb = np.zeros(nvar); ub2 = ub.copy()
    for k, isint in enumerate(var):
        if isint: lb[k] = ub2[k] = round(res.x[k])
    r2 = milp(cost, constraints=LinearConstraint(A.tocsr(), lo, hi), integrality=np.ones(nvar, int), bounds=Bounds(lb, ub2),
              options={"time_limit": 900.0, "disp": False})
    print("integral traces with these vias:", r2.status, r2.message, "escaped", None if r2.x is None else round(sum(r2.x[e] for e in src_out), 2))
    if r2.x is not None: res = r2
if res.x is not None:
    x = res.x
    esc = sum(x[e] for e in src_out)
    print(f"escaped {esc:.1f} of {nsig}; LP bound {getattr(res, 'mip_dual_bound', None)}")
    stuck = [balls[bi][3] for bi, b in enumerate(balls) if b[4] and sum(x[e] for e in outflow[nodes[('b', bi, 0)]]) < 0.5]
    print("not escaped:", stuck)
    nv_used = sum(1 for k, isint in enumerate(var) if isint and x[k] > 0.5)
    print("vias used", nv_used)
    out = {"comp": comp, "escaped": esc, "nsig": nsig, "stuck": stuck,
           "gx": gx.tolist(), "gy": gy.tolist(), "edges": [(u, v) for (u, v, e) in edges if x[e] > 0.5],
           "nodes": {str(v): k for k, v in nodes.items()}, "vias": [(gx[i], gy[j]) for (i, j), vv in vias.items() if x[vv] > 0.5],
           "vip": [(balls[bi][0], balls[bi][1]) for bi, vp in ballvia.items() if x[vp] > 0.5]}
    json.dump(out, open(f"cap-{comp}-{P}-{ox}-{oy}{''.join(f.replace('=','_').replace(',','_') for f in flags if not f.startswith('--time'))}.json", "w"), default=str)
