"""Clear a via's strict 0.20 mm hole rule by moving it to a legal site nearby and re-routing only its own two stubs.

The via joins two traces (one per layer) at their ends. For each trace, cut points are tried back along the trace
(up to MAX_CUT mm); the part beyond the cut is replaced by a new route to the new via site. Legality uses distance
transforms of the other-net copper on each layer (pads with the evaluator's shapes, traces, via lands on every
layer) and of the drilled holes, on a RES mm raster with margins; the result is then re-checked exactly with
shapely (same limits as evaluate.py / check.py: hole to foreign copper 0.2, land and trace to foreign copper 0.1,
hole to any other hole 0.2, foreign hole to trace 0.2). Nothing outside the two stubs and the via moves.
Usage: python3 local_reroute.py <copper.json> <pads.json> <out.json> x,y [x,y ...]
"""
import json, math, sys, heapq
import numpy as np
from scipy.ndimage import distance_transform_edt
from shapely.geometry import Point, LineString, box
from shapely.strtree import STRtree

RES, GRID, HALF = 0.004, 0.01, 1.3
MAX_CUT = float(__import__("os").environ.get("MAX_CUT", 1.6))
M_HOLE, M_CU = 0.006, 0.005           # raster margins (exact check afterwards uses 0.0015 / 0.0002)
X_HOLE, X_CU = 0.0015, 0.0002
LAYERS = ["top", "inner1", "inner2", "inner3", "inner4", "bottom"]
cu = json.load(open(sys.argv[1])); P = json.load(open(sys.argv[2])); out = sys.argv[3]
targets = [tuple(map(float, a.split(","))) for a in sys.argv[4:]]
fvias = [dict(v, net="GND") for v in P["footprintVias"]]

def pad_geom(p):
    return Point(p["x"], p["y"]).buffer(p["w"] / 2, 24) if p["shape"] == "circle" else box(p["x"] - p["w"] / 2, p["y"] - p["h"] / 2, p["x"] + p["w"] / 2, p["y"] + p["h"] / 2)
def tgeom(t): return LineString([(q["x"], q["y"]) for q in t["pts"]]).buffer(t["w"] / 2, 12)
def foreign(a, b): return b is None or a != b

def obstacles(net, skip_via, skip_traces):
    cu_items = {l: [] for l in LAYERS}; holes = []
    for p in P["pads"]:
        if foreign(net, p["net"]): cu_items[p["layer"]].append(pad_geom(p))
    for i, t in enumerate(cu["traces"]):
        if i not in skip_traces and foreign(net, t["net"]): cu_items[t["layer"]].append(tgeom(t))
    for i, v in enumerate(cu["vias"] + fvias):
        if i == skip_via: continue
        holes.append((v["net"], Point(v["x"], v["y"]).buffer(v["hole"] / 2, 32)))
        if foreign(net, v["net"]):
            g = Point(v["x"], v["y"]).buffer(v["d"] / 2, 32)
            for l in LAYERS: cu_items[l].append(g)
    return cu_items, holes

def raster(geoms, x0, y0, n):
    """Boolean mask of the geometries on an n x n raster (cell centres)."""
    from shapely import contains_xy
    from shapely.ops import unary_union
    xs = x0 + (np.arange(n) + .5) * RES
    X, Y = np.meshgrid(xs, y0 + (np.arange(n) + .5) * RES)
    win = box(x0, y0, x0 + n * RES, y0 + n * RES)
    gs = [g for g in geoms if g.intersects(win)]
    if not gs: return np.zeros((n, n), bool)
    return contains_xy(unary_union(gs), X, Y)

def exact_ok(net, vpos, v, new_traces, cu_items, holes):
    hole = Point(*vpos).buffer(v["hole"] / 2, 32); land = Point(*vpos).buffer(v["d"] / 2, 32)
    trees = {l: STRtree(cu_items[l]) for l in LAYERS}
    for l in LAYERS:
        for j in trees[l].query(hole.buffer(.25)):
            g = cu_items[l][j]
            if hole.distance(g) < .2 + X_HOLE or land.distance(g) < .1 + X_CU: return "via-cu " + l
    for n, h in holes:
        if hole.distance(h) < .2 + X_HOLE: return "via-drill"
    for t in new_traces:
        g = tgeom(t)
        for j in trees[t["layer"]].query(g.buffer(.15)):
            if g.distance(cu_items[t["layer"]][j]) < .1 + X_CU: return "trace-cu " + t["layer"]
        for n, h in holes:
            if foreign(net, n) and g.distance(h) < .2 + X_HOLE: return "trace-hole " + t["layer"]
    return None

def astar(free, start, goals_cost):
    """8-connected Dijkstra on the boolean grid `free` from `start` (cell) to any goal cell; returns path cells."""
    n = free.shape[0]; dist = {start: 0.0}; prev = {}; pq = [(0.0, start)]
    nb = [(1, 0, 1), (-1, 0, 1), (0, 1, 1), (0, -1, 1), (1, 1, math.sqrt(2)), (1, -1, math.sqrt(2)), (-1, 1, math.sqrt(2)), (-1, -1, math.sqrt(2))]
    best = None
    while pq:
        d, c = heapq.heappop(pq)
        if d > dist.get(c, 1e18): continue
        if c in goals_cost:
            tot = d * GRID + goals_cost[c]
            if best is None or tot < best[0]: best = (tot, c)
        if best is not None and d * GRID > best[0]: break
        for dx, dy, w in nb:
            q = (c[0] + dx, c[1] + dy)
            if not (0 <= q[0] < n and 0 <= q[1] < n) or not free[q[1], q[0]]: continue
            nd = d + w
            if nd < dist.get(q, 1e18): dist[q] = nd; prev[q] = c; heapq.heappush(pq, (nd, q))
    if best is None: return None
    path = [best[1]]
    while path[-1] != start: path.append(prev[path[-1]])
    return best[0], path[::-1]

def simplify(pts, ok_seg):
    out = [pts[0]]; i = 0
    while i < len(pts) - 1:
        j = len(pts) - 1
        while j > i + 1 and not ok_seg(pts[i], pts[j]): j -= 1
        out.append(pts[j]); i = j
    return out

report = []
for tx, ty in targets:
    vi = min(range(len(cu["vias"])), key=lambda i: math.hypot(cu["vias"][i]["x"] - tx, cu["vias"][i]["y"] - ty))
    v = cu["vias"][vi]; net = v["net"]
    hits = [(ti, k) for ti, t in enumerate(cu["traces"]) if t["net"] == net for k, q in enumerate(t["pts"]) if abs(q["x"] - v["x"]) < 1e-6 and abs(q["y"] - v["y"]) < 1e-6]
    assert len(hits) == 2 and all(k in (0, len(cu["traces"][ti]["pts"]) - 1) for ti, k in hits), hits
    cu_items, holes = obstacles(net, vi, {ti for ti, _ in hits})
    x0, y0 = v["x"] - HALF, v["y"] - HALF; n = int(2 * HALF / RES)
    dcu = {l: distance_transform_edt(~raster(cu_items[l], x0, y0, n)) * RES for l in LAYERS}
    dho_all = distance_transform_edt(~raster([h for _, h in holes], x0, y0, n)) * RES
    dho_for = distance_transform_edt(~raster([h for nn, h in holes if foreign(net, nn)], x0, y0, n)) * RES
    # coarse grid sampling of the rasters
    ng = int(2 * HALF / GRID); idx = lambda i: min(n - 1, int((i + .5) * GRID / RES))
    sample = lambda D: np.array([[D[idx(r), idx(c)] for c in range(ng)] for r in range(ng)])
    via_free = np.ones((ng, ng), bool)
    if __import__('os').environ.get('DBG'):
        for l in LAYERS: print(l, float((sample(dcu[l]) >= .281).mean()))
        print('holes', float((sample(dho_all) >= .281).mean()))
    for l in LAYERS: via_free &= sample(dcu[l]) >= max(v["hole"] / 2 + .2, v["d"] / 2 + .1) + M_HOLE
    via_free &= sample(dho_all) >= v["hole"] / 2 + .2 + M_HOLE
    gx = lambda c: x0 + (c + .5) * GRID; cell = lambda x, y: (int((x - x0) / GRID), int((y - y0) / GRID))
    # per trace: free grid on its layer and its cut candidates (goal cells with the kept length's change)
    legs = []
    for ti, k in hits:
        t = cu["traces"][ti]; pts = [(q["x"], q["y"]) for q in t["pts"]]
        if k == 0: pts = pts[::-1]                       # make the via the last point
        free = (sample(dcu[t["layer"]]) >= t["w"] / 2 + .1 + M_CU) & (sample(dho_for) >= t["w"] / 2 + .2 + M_CU)
        goals = {}; acc = 0.0
        for c in range(len(pts) - 2, -1, -1):
            acc += math.dist(pts[c], pts[c + 1])
            if acc > MAX_CUT: break
            gc = cell(*pts[c])
            if 0 <= gc[0] < ng and 0 <= gc[1] < ng: goals[gc] = (c, acc)
        legs.append(dict(ti=ti, k=k, t=t, pts=pts, free=free, goals=goals))
    # candidate via sites: legal cells, nearest first
    vc = cell(v["x"], v["y"]); cands = sorted(((c, r) for r in range(ng) for c in range(ng) if via_free[r, c]), key=lambda q: math.dist(q, vc))
    import os
    if os.environ.get('DBG'): print('via cells', len(cands), 'goals', [len(L['goals']) for L in legs], 'free frac', [float(L['free'].mean()) for L in legs], 'nearest', cands[0] if cands else None, vc)
    best = None; fails = {}
    for site in cands[:400]:
        if best and math.dist(site, vc) * GRID > best[0]: break
        tot = 0.0; plan = []
        for L in legs:
            free = L["free"].copy(); free[site[1], site[0]] = True
            for g in L["goals"]: free[g[1], g[0]] = True
            r = astar(free, site, {g: 0.0 for g in L["goals"]})
            if r is None: plan = None; fails['route-'+L['t']['layer']] = fails.get('route-'+L['t']['layer'],0)+1; break
            length, path = r; c, removed = L["goals"][path[-1]]
            tot += abs(length - removed); plan.append((L, path, c))
        if plan is None: continue
        score = tot + math.dist(site, vc) * GRID
        if best is None or score < best[0]:
            new = []; ok = True
            for L, path, c in plan:
                route = [(gx(p[0]), gx(p[1])) for p in path]; route[0] = (gx(site[0]), gx(site[1])); route[-1] = L["pts"][c]
                def ok_seg(a, b, L=L):
                    s = LineString([a, b]).buffer(L["t"]["w"] / 2, 8)
                    return all(s.distance(g) >= .1 + X_CU for g in cu_items[L["t"]["layer"]] if g.distance(s) < .2) and all(s.distance(h) >= .2 + X_HOLE for nn, h in holes if foreign(net, nn) and h.distance(s) < .3)
                route = simplify(route, ok_seg)
                kept = L["pts"][:c + 1]; newpts = kept + route[::-1][1:]
                if L["k"] == 0: newpts = newpts[::-1]
                new.append((L["ti"], dict(L["t"], pts=[{"x": x, "y": y} for x, y in newpts])))
            vpos = (gx(site[0]), gx(site[1]))
            why = exact_ok(net, vpos, v, [t for _, t in new], cu_items, holes)
            if why is None: best = (score, vpos, new)
            else: fails[why] = fails.get(why, 0) + 1
    if best is None:
        report.append(dict(via=v.get("_orig_via_index"), net=net, result="no legal site/route", fails=fails)); continue
    score, vpos, new = best
    old_len = sum(math.dist((a["x"], a["y"]), (b["x"], b["y"])) for ti, _ in hits for a, b in zip(cu["traces"][ti]["pts"], cu["traces"][ti]["pts"][1:]))
    for ti, t in new: cu["traces"][ti] = t
    new_len = sum(math.dist((a["x"], a["y"]), (b["x"], b["y"])) for ti, _ in hits for a, b in zip(cu["traces"][ti]["pts"], cu["traces"][ti]["pts"][1:]))
    report.append(dict(via=v.get("_orig_via_index"), net=net, moved_mm=round(math.dist(vpos, (v["x"], v["y"])), 3), length_change_mm=round(new_len - old_len, 3)))
    v["x"], v["y"] = vpos
json.dump(cu, open(out, "w"))
for r in report: print(r)
