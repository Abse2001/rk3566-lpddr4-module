"""Local rip-up and re-route around one via that breaks the strict 0.20 mm hole rule.

Inside a window of half-size W around the via, the via's own two stubs and the pieces of movable other-net traces
are removed; the via is placed at a legal site and every removed piece is routed again between its kept end points
(8-direction grid search on distance-transform clearance maps, then simplified), one at a time, each seeing the
copper already routed. Fixed: pads, every other via, DDR nets and differential pairs (FIXED_PREFIX), all copper
outside the window. Limits (exact shapely check at the end): hole to foreign copper 0.2 mm (every layer), via land
and trace to foreign copper 0.1 mm, hole to any other hole 0.2 mm, foreign hole to trace 0.2 mm.
Usage: python3 local_shove.py <copper.json> <pads.json> <out.json> x,y [x,y ...]   (env W=0.35,0.5,0.7)
"""
import json, math, sys, os, heapq, itertools
import numpy as np
from scipy.ndimage import distance_transform_edt
from shapely import contains_xy
from shapely.geometry import Point, LineString, box
from shapely.ops import unary_union
from shapely.strtree import STRtree

RES, GRID, HALF = 0.004, 0.01, 1.4
WS = [float(w) for w in os.environ.get("W", "0.3,0.45,0.6,0.8").split(",")]
FIXED_PREFIX = ("DDR_", "HDMI_TX_D", "HDMI_TX_CLK", "MIPI_", "PCIE20_", "USB_OTG0_D", "GND_")
M_HOLE, M_CU = 0.006, 0.005
X_HOLE, X_CU = 0.0015, -0.0001   # moved-via hole margin; copper uses check.py's own tolerance (unchanged parts of
                                  # a re-routed trace may sit exactly at 0.1 mm)
X_TH = -0.0001                    # foreign hole to (partly unchanged) trace, as evaluate.py
LAYERS = ["top", "inner1", "inner2", "inner3", "inner4", "bottom"]
cu = json.load(open(sys.argv[1])); P = json.load(open(sys.argv[2])); out = sys.argv[3]
targets = [tuple(map(float, a.split(","))) for a in sys.argv[4:]]
fvias = [dict(v, net="GND") for v in P["footprintVias"]]
def pad_geom(p): return Point(p["x"], p["y"]).buffer(p["w"] / 2, 24) if p["shape"] == "circle" else box(p["x"] - p["w"] / 2, p["y"] - p["h"] / 2, p["x"] + p["w"] / 2, p["y"] + p["h"] / 2)
def lgeom(pts, w): return LineString(pts).buffer(w / 2, 12) if len(pts) > 1 else Point(pts[0]).buffer(w / 2, 12)
def foreign(a, b): return a is None or b is None or a != b
def plen(pts): return sum(math.dist(a, b) for a, b in zip(pts, pts[1:]))

def subdivide(pts, step=0.1):
    out = [pts[0]]
    for a, b in zip(pts, pts[1:]):
        n = max(1, int(math.ceil(math.dist(a, b) / step)))
        out += [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(1, n + 1)]
    return out

def astar(free, start, goal):
    n = free.shape[0]; dist = {start: 0.0}; prev = {}
    h = lambda c: math.dist(c, goal)
    pq = [(h(start), 0.0, start)]
    nb = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0), (1, 1, 1.4142), (1, -1, 1.4142), (-1, 1, 1.4142), (-1, -1, 1.4142)]
    while pq:
        f, d, c = heapq.heappop(pq)
        if c == goal:
            path = [c]
            while path[-1] != start: path.append(prev[path[-1]])
            return d * GRID, path[::-1]
        if d > dist.get(c, 1e18): continue
        for dx, dy, w in nb:
            q = (c[0] + dx, c[1] + dy)
            if not (0 <= q[0] < n and 0 <= q[1] < n) or not free[q[1], q[0]]: continue
            nd = d + w + (0.15 if (dx and dy) else 0)    # mild preference for straight runs
            if nd < dist.get(q, 1e18): dist[q] = nd; prev[q] = c; heapq.heappush(pq, (nd + h(q), nd, q))
    return None

def solve(vi, W):
    v = cu["vias"][vi]; net = v["net"]; vx, vy = v["x"], v["y"]
    win = box(vx - W, vy - W, vx + W, vy + W)
    # pieces to re-route: (trace index, start vertex idx, end vertex idx, subdivided pts)
    pieces = []; touched = {}
    for ti, t in enumerate(cu["traces"]):
        own = t["net"] == net and any(abs(q["x"] - vx) < 1e-6 and abs(q["y"] - vy) < 1e-6 for q in (t["pts"][0], t["pts"][-1]))
        if not own and (t["net"].startswith(FIXED_PREFIX) or t["net"] == net): continue
        pts = [(q["x"], q["y"]) for q in t["pts"]]
        if not LineString(pts).intersects(win) if len(pts) > 1 else True: continue
        sp = subdivide(pts); inside = [win.contains(Point(p)) for p in sp]
        if own:
            if abs(sp[0][0] - vx) < 1e-6 and abs(sp[0][1] - vy) < 1e-6: sp = sp[::-1]; inside = inside[::-1]
            a = max([i for i in range(len(sp)) if not inside[i]], default=0)
            touched[ti] = dict(sp=sp, runs=[(a, len(sp) - 1)], own=True)
            continue
        runs = []; i = 0
        while i < len(sp):
            if inside[i]:
                j = i
                while j + 1 < len(sp) and inside[j + 1]: j += 1
                runs.append((max(0, i - 1), min(len(sp) - 1, j + 1))); i = j + 1
            else: i += 1
        if runs: touched[ti] = dict(sp=sp, runs=runs, own=False)
    # static obstacles: everything except the via and the removed runs
    static = {l: [] for l in LAYERS}; holes = []
    for p in P["pads"]: static[p["layer"]].append((p["net"], pad_geom(p)))
    for ti, t in enumerate(cu["traces"]):
        if ti in touched:
            T = touched[ti]; keep = []; last = 0
            for a, b in T["runs"]:
                if a > last: keep.append(T["sp"][last:a + 1])
                last = b
            if last < len(T["sp"]) - 1 and not T["own"]: keep.append(T["sp"][last:])
            if T["own"]: keep = [T["sp"][:T["runs"][0][0] + 1]]
            for k in keep:
                if len(k) > 1: static[t["layer"]].append((t["net"], lgeom(k, t["w"])))
        else: static[t["layer"]].append((t["net"], lgeom([(q["x"], q["y"]) for q in t["pts"]], t["w"])))
    for i, o in enumerate(cu["vias"] + fvias):
        if i == vi: continue
        holes.append((o["net"], Point(o["x"], o["y"]).buffer(o["hole"] / 2, 32)))
        g = Point(o["x"], o["y"]).buffer(o["d"] / 2, 32)
        for l in LAYERS: static[l].append((o["net"], g))
    x0, y0 = vx - HALF, vy - HALF; n = int(2 * HALF / RES); ng = int(2 * HALF / GRID)
    X, Y = np.meshgrid(x0 + (np.arange(n) + .5) * RES, y0 + (np.arange(n) + .5) * RES)
    region = box(x0, y0, x0 + 2 * HALF, y0 + 2 * HALF)
    def mask(geoms):
        gs = [g for g in geoms if g.intersects(region)]
        return contains_xy(unary_union(gs), X, Y) if gs else np.zeros((n, n), bool)
    idx = np.minimum(n - 1, ((np.arange(ng) + .5) * GRID / RES).astype(int))
    samp = lambda D: D[np.ix_(idx, idx)]
    cell = lambda x, y: (int((x - x0) / GRID), int((y - y0) / GRID)); gx = lambda c: x0 + (c + .5) * GRID; gy = lambda c: y0 + (c + .5) * GRID
    # masks per net are needed (foreign = not my net); keep per-layer list and build on demand
    new_cu = {l: [] for l in LAYERS}
    def free_for(netn, layer, w):
        D = distance_transform_edt(~mask([g for nn, g in static[layer] + new_cu[layer] if foreign(nn, netn)])) * RES
        H = distance_transform_edt(~mask([h for nn, h in holes + new_holes if foreign(nn, netn)])) * RES
        return (samp(D) >= w / 2 + .1 + M_CU) & (samp(H) >= w / 2 + .2 + M_CU)
    new_holes = []
    # via sites
    Dl = [samp(distance_transform_edt(~mask([g for nn, g in static[l] if foreign(nn, net)])) * RES) for l in LAYERS]
    Dh = samp(distance_transform_edt(~mask([h for _, h in holes])) * RES)
    ok = np.logical_and.reduce([d >= max(v["hole"] / 2 + .2, v["d"] / 2 + .1) + M_HOLE for d in Dl] + [Dh >= v["hole"] / 2 + .2 + M_HOLE])
    vc = cell(vx, vy)
    sites = sorted(((c, r) for r in range(ng) for c in range(ng) if ok[r, c] and math.dist((c, r), vc) * GRID <= W), key=lambda q: math.dist(q, vc))
    if not sites: return None, "no via site in window"
    FAILS = {}
    order = sorted(touched, key=lambda ti: (not touched[ti]["own"], plen(touched[ti]["sp"])))
    run_geom = {ti: [lgeom(touched[ti]["sp"][a:b + 1], cu["traces"][ti]["w"]) for a, b in touched[ti]["runs"]] for ti in touched}
    for site in sites[:int(os.environ.get("SITES", 25))]:
      sx, sy = gx(site[0]), gy(site[1])
      hole0 = Point(sx, sy).buffer(v["hole"] / 2, 32); land0 = Point(sx, sy).buffer(v["d"] / 2, 32)
      # rip only what the new via conflicts with; widen per layer when a stub cannot get through
      rip = {ti for ti in touched if touched[ti]["own"] or any(hole0.distance(g) < .2 + M_HOLE or land0.distance(g) < .1 + M_CU for g in run_geom[ti])}
      widened = set()
      while True:
        new_cu = {l: [] for l in LAYERS}; new_holes = [(net, hole0)]
        for l in LAYERS: new_cu[l].append((net, land0))
        for ti in touched:
            if ti not in rip:
                for g in run_geom[ti]: new_cu[cu["traces"][ti]["layer"]].append((cu["traces"][ti]["net"], g))
        result = {}; failed = None; failed_layer = None
        for ti in [x for x in order if x in rip]:
            t = cu["traces"][ti]; T = touched[ti]; free = free_for(t["net"], t["layer"], t["w"]); routes = []
            for a, b in T["runs"]:
                A = T["sp"][a]; B = (sx, sy) if T["own"] else T["sp"][b]
                ca, cb = cell(*A), cell(*B)
                if not (0 <= ca[0] < ng and 0 <= ca[1] < ng and 0 <= cb[0] < ng and 0 <= cb[1] < ng): failed = f"end outside region {t['net']} A={A} B={B} own={T['own']} run={(a,b)} n={len(T['sp'])}"; break
                f2 = free.copy(); f2[ca[1], ca[0]] = f2[cb[1], cb[0]] = True
                r = astar(f2, ca, cb)
                if r is None: failed = f"route {t['net']} {t['layer']}"; failed_layer = t["layer"]; break
                pts = [A] + [(gx(c[0]), gy(c[1])) for c in r[1][1:-1]] + [B]
                # simplify by line of sight on the free grid (exact check later)
                def clear(p, q):
                    m = max(2, int(math.dist(p, q) / (GRID / 2)))
                    for k in range(m + 1):
                        c = cell(p[0] + (q[0] - p[0]) * k / m, p[1] + (q[1] - p[1]) * k / m)
                        if not (0 <= c[0] < ng and 0 <= c[1] < ng) or not f2[c[1], c[0]]: return False
                    return True
                s = [pts[0]]; i = 0
                while i < len(pts) - 1:
                    j = len(pts) - 1
                    while j > i + 1 and not clear(pts[i], pts[j]): j -= 1
                    s.append(pts[j]); i = j
                routes.append(((a, b), s)); new_cu[t["layer"]].append((t["net"], lgeom(s, t["w"])))
            if failed: break
            result[ti] = routes
        if failed and failed_layer and failed_layer not in widened:
            widened.add(failed_layer); add = {ti for ti in touched if cu["traces"][ti]["layer"] == failed_layer} - rip
            if add: rip |= add; continue
        break
      if failed: FAILS[failed] = FAILS.get(failed, 0) + 1; continue
      if True:
        # rebuild the touched traces
        newtraces = {}
        for ti, routes in result.items():
            T = touched[ti]; sp = T["sp"]
            if T["own"]:
                pts = sp[:T["runs"][0][0] + 1] + routes[0][1][1:]
            else:
                pts = []; last = 0
                for (a, b), s in routes: pts += sp[last:a] + s; last = b + 1
                pts += sp[last:]
            # drop collinear subdivision points
            q = [pts[0]]
            for p in pts[1:]:
                if math.dist(p, q[-1]) < 1e-9: continue
                if len(q) >= 2:
                    (ax, ay), (bx, by) = q[-2], q[-1]
                    if abs((bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax)) < 1e-9: q[-1] = p; continue
                q.append(p)
            if touched[ti]["own"] and cu["traces"][ti]["pts"][0]["x"] == vx and cu["traces"][ti]["pts"][0]["y"] == vy: q = q[::-1]
            newtraces[ti] = dict(cu["traces"][ti], pts=[{"x": x, "y": y} for x, y in q])
        why = exact(vi, (sx, sy), newtraces)
        if why: FAILS["exact " + why] = FAILS.get("exact " + why, 0) + 1; continue
        return (sx, sy, newtraces), None
    return None, f"W={W} sites={len(sites)} touched={[cu['traces'][t]['net']+':'+cu['traces'][t]['layer'] for t in touched]} fails={FAILS}"

def exact(vi, vpos, newtraces):
    v = cu["vias"][vi]; net = v["net"]
    traces = [newtraces.get(i, t) for i, t in enumerate(cu["traces"])]
    vias = [dict(o, x=vpos[0], y=vpos[1]) if i == vi else o for i, o in enumerate(cu["vias"])] + fvias
    cx, cy = vpos; R = HALF + .3
    near = lambda g: g.intersects(box(cx - R, cy - R, cx + R, cy + R))
    items = {l: [] for l in LAYERS}
    for p in P["pads"]:
        g = pad_geom(p)
        if near(g): items[p["layer"]].append((p["net"], g, ("pad",)))
    for i, t in enumerate(traces):
        g = lgeom([(q["x"], q["y"]) for q in t["pts"]], t["w"])
        if near(g): items[t["layer"]].append((t["net"], g, ("trace", i)))
    hole_list = []
    for i, o in enumerate(vias):
        g = Point(o["x"], o["y"]).buffer(o["d"] / 2, 32)
        if not near(g): continue
        hole_list.append((o["net"], Point(o["x"], o["y"]).buffer(o["hole"] / 2, 32), i))
        for l in LAYERS: items[l].append((o["net"], g, ("via", i)))
    changed = set(newtraces)
    for l in LAYERS:
        its = items[l]; tree = STRtree([x[1] for x in its])
        for a, (na, ga, ka) in enumerate(its):
            relevant = (ka[0] == "trace" and ka[1] in changed) or (ka[0] == "via" and ka[1] == vi)
            if not relevant: continue
            for j in tree.query(ga.buffer(.1 + X_CU)):
                nb_, gb, kb = its[j]
                if j == a or not foreign(na, nb_): continue
                if ga.distance(gb) < .1 + X_CU: return f"cu {l} {na}{ka}/{nb_}{kb} d={ga.distance(gb):.4f}"
    for nh, h, i in hole_list:
        for l in LAYERS:
            for nn, g, k in items[l]:
                if not foreign(nh, nn) or (k[0] == "via" and k[1] == i): continue
                relevant = i == vi or (k[0] == "trace" and k[1] in changed)
                lim = .2 + (X_HOLE if i == vi else X_TH)
                if relevant and h.distance(g) < lim: return f"hole {l} {nh}/{nn} d={h.distance(g):.4f}"
        for nh2, h2, i2 in hole_list:
            if i2 != i and (i == vi or i2 == vi) and h.distance(h2) < .2 + X_HOLE: return "drill"
    return None

report = []
for tx, ty in targets:
    vi = min(range(len(cu["vias"])), key=lambda i: math.hypot(cu["vias"][i]["x"] - tx, cu["vias"][i]["y"] - ty))
    v = cu["vias"][vi]; done = None; why = None
    for W in WS:
        res, why = solve(vi, W)
        if res: done = (W, res); break
    if not done:
        report.append(dict(via=v.get("_orig_via_index"), net=v["net"], result="FAILED", why=why)); continue
    W, (sx, sy, newtraces) = done
    dl = {cu["traces"][ti]["net"]: round(plen([(q["x"], q["y"]) for q in t["pts"]]) - plen([(q["x"], q["y"]) for q in cu["traces"][ti]["pts"]]), 3) for ti, t in newtraces.items()}
    for ti, t in newtraces.items(): cu["traces"][ti] = t
    report.append(dict(via=v.get("_orig_via_index"), net=v["net"], window=W, moved_mm=round(math.dist((sx, sy), (v["x"], v["y"])), 3), length_change=dl))
    v["x"], v["y"] = sx, sy
    json.dump(cu, open(out, "w"))
    print(report[-1], flush=True)
json.dump(cu, open(out, "w"))
for r in report:
    if r.get("result"): print(r)
