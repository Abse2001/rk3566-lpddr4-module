# Straps for overloaded supply copper: where the DC current solve (si/power_dc.py) finds a chain of trace pieces
# carrying more than their width is rated for, a second path of the same net is added on the same layer between the
# two ends of the chain, along the lane with the most room (Dijkstra on a 0.02 mm grid over the distance to the
# nearest other-net copper; every piece as wide as the room there allows, up to the width the current needs). The old
# copper stays, so nothing is disconnected; the current divides between the two. A strap keeps GAP to every
# other-net trace, pad and via on its layer, 0.3 mm to the board edge and mounting holes, and stays out of the
# return-path zone of fast traces on the next layer. Layers: top, bottom, inner3 (not the plane layers).
# Usage: COPPER=... PLANES=... python3 strap.py   (rewrites COPPER)
import json, os, sys, math, re, heapq, collections
import numpy as np, shapely
from shapely.geometry import Point, LineString, box
from shapely.ops import unary_union
from scipy.ndimage import distance_transform_edt
D = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, D + "/../si"); import power_dc
CP = os.environ["COPPER"]; cu = json.load(open(CP)); pl = json.load(open(os.environ["PLANES"]))
P = json.load(open(D + "/../design/pads.json")); pads, fvias, B = P["pads"], P["footprintVias"], P["board"]
GAP, G, EDGE, MINLEN, ROUNDS = 0.1, 0.02, 0.3, 0.8, int(os.environ.get("ROUNDS", 3))
LAYERS_OK = os.environ.get("LAYERS", "top,bottom,inner3").split(","); VERB = bool(os.environ.get("VERB"))
FAST = re.compile(r"^(HDMI_TX_[CD]|MIPI_|PCIE20_|USB_OTG0_D|EMMC_|CM4_SD_|DDR_)")
REF_OF = {"inner1": ("top",), "inner4": ("bottom", "inner3"), "inner2": ("inner3",)}
padg = lambda p: Point(p["x"], p["y"]).buffer(p["w"] / 2, 16) if p["shape"] == "circle" else box(p["x"] - p["w"] / 2, p["y"] - p["h"] / 2, p["x"] + p["w"] / 2, p["y"] + p["h"] / 2)
tg = lambda t: LineString([(q["x"], q["y"]) for q in t["pts"]]).buffer(t["w"] / 2)
def w_need(amps):
    w = 0.1
    while power_dc.i_max(w, True) < amps and w < 2.0: w += 0.02
    return round(w, 2)
def strap(net, layer, A, Bp, target):
    x0, x1 = min(A[0], Bp[0]) - 1.5, max(A[0], Bp[0]) + 1.5; y0, y1 = min(A[1], Bp[1]) - 1.5, max(A[1], Bp[1]) + 1.5; win = box(x0, y0, x1, y1)
    o = [padg(p) for p in pads if p["layer"] == layer and p["net"] != net]
    o += [tg(t) for t in cu["traces"] if t["layer"] == layer and t["net"] != net and len(t["pts"]) > 1]
    o += [Point(v["x"], v["y"]).buffer(v["d"] / 2) for v in cu["vias"] + [dict(v, net="GND") for v in fvias] if v["net"] != net]
    o += [LineString([(q["x"], q["y"]) for q in t["pts"]]).buffer(t["w"] / 2 + 3 * 0.0764 - GAP) for t in cu["traces"] if t["layer"] in REF_OF.get(layer, ()) and FAST.match(t["net"]) and len(t["pts"]) > 1]
    e = EDGE - GAP
    o += [box(B["x0"] - 5, B["y0"] - 5, B["x0"] + e, B["y1"] + 5), box(B["x1"] - e, B["y0"] - 5, B["x1"] + 5, B["y1"] + 5), box(B["x0"] - 5, B["y0"] - 5, B["x1"] + 5, B["y0"] + e), box(B["x0"] - 5, B["y1"] - e, B["x1"] + 5, B["y1"] + 5)]
    o += [Point(h).buffer(1.35 + e) for h in ((0, 0), (33, 0), (0, -48), (33, -48))]
    u = unary_union([g for g in o if g.intersects(win)])
    own = unary_union([tg(t) for t in cu["traces"] if t["layer"] == layer and t["net"] == net and len(t["pts"]) > 1 and tg(t).intersects(win)] + [padg(p) for p in pads if p["layer"] == layer and p["net"] == net and padg(p).intersects(win)])
    xs = np.arange(x0, x1, G); ys = np.arange(y0, y1, G); X, Y = np.meshgrid(xs, ys)
    blocked = shapely.contains_xy(u, X, Y) if not u.is_empty else np.zeros(X.shape, bool)
    dist = distance_transform_edt(~blocked) * G
    wmax = np.clip(2 * (dist - GAP - 1.5 * G) - 0.01, 0, target); ok = wmax >= 0.1 - 1e-9
    ij = lambda p: (int(round((p[1] - y0) / G)), int(round((p[0] - x0) / G)))
    s, e_ = ij(A), ij(Bp)
    inown = shapely.contains_xy(own, X, Y)  # the strap may start / end anywhere on the net's own copper near A / B
    near = lambda c, p: math.hypot(X[c] - p[0], Y[c] - p[1]) < 0.6
    cost = np.full(X.shape, np.inf); prev = {}; h = [(0.0, s[0], s[1])]; cost[s] = 0; end = None
    while h:
        c, i, j = heapq.heappop(h)
        if c > cost[i, j]: continue
        if (i, j) == e_ or (inown[i, j] and math.hypot(X[i, j] - Bp[0], Y[i, j] - Bp[1]) < 0.2 and (i, j) != s): end = (i, j); break
        for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            ii, jj = i + di, j + dj
            if not (0 <= ii < X.shape[0] and 0 <= jj < X.shape[1]): continue
            free = ok[ii, jj] or (inown[ii, jj] and (near((ii, jj), A) or near((ii, jj), Bp)))  # leaving / entering through own copper
            if not free: continue
            wv = max(wmax[ii, jj], 0.1)
            nc = c + math.hypot(di, dj) * G * (1 + 8 * (1 - wv / target) ** 2)
            if nc < cost[ii, jj]: cost[ii, jj] = nc; prev[(ii, jj)] = (i, j); heapq.heappush(h, (nc, ii, jj))
    if end is None: return None
    path = [end]
    while path[-1] in prev: path.append(prev[path[-1]])
    path = path[::-1]
    q = lambda c: target if wmax[c] >= target else math.floor(wmax[c] / 0.05 + 1e-6) * 0.05
    cells = [c for c in path if ok[c]]  # the part outside (or legally wide on) own copper
    if len(cells) < 5: return None
    mid = [q(c) for c in path if ok[c] and not near(c, A) and not near(c, Bp)]
    if not mid: return None
    out = []; cur = [path[0]]
    for c in path[1:]:
        if (q(c) if ok[c] else -1) != (q(cur[-1]) if ok[cur[-1]] else -1): out.append(cur); cur = [cur[-1], c]
        else: cur.append(c)
    out.append(cur); traces = []
    for r in out:
        ws = [q(c) for c in r[1:] if ok[c]]
        w = round(min(ws), 3) if ws else 0.1  # inside own copper next to an obstacle: a 0.1 mm link (it lies on existing copper)
        w = max(w, 0.1); pts = [(float(X[c]), float(Y[c])) for c in r]; simp = [pts[0]]; k = 0
        while k < len(pts) - 1:
            m = len(pts) - 1
            while m > k + 1 and not u.is_empty and LineString([pts[k], pts[m]]).buffer(w / 2).distance(u) < GAP - 1e-6: m -= 1
            simp.append(pts[m]); k = m
        if len(simp) < 2 or LineString(simp).length < 1e-6: continue
        g = LineString(simp).buffer(w / 2)
        if not u.is_empty and g.distance(u) < GAP - 1e-6: return None
        traces.append({"pts": [{"x": round(x, 4), "y": round(y, 4)} for x, y in simp], "layer": layer, "w": w, "net": net})
    return traces, min(mid)
# ---- stitch mode: more vias for an overloaded via -------------------------------------------------------------
# For a via carrying more than VIA_OK: a new via is placed on the net's own copper of one layer the via joins
# (within R mm of it, clear of every other net on all six layers, PITCH from every other via), and joined on the
# other layer by a strap back to the old via. Both vias then share the current.
VIA_OK, PITCH, VD, VH, R = 0.6, 0.45, 0.25, 0.15, float(os.environ.get("R", 2.5))
ALL = ["top", "inner1", "inner2", "inner3", "inner4", "bottom"]
def stitch_round():
    res = power_dc.run(cu, pl, pads); n_add = 0
    for r in res:
        net = r["net"]
        if net.startswith("SW"): continue
        hot = sorted([v for v in r.get("via_currents", []) if v[2] > VIA_OK], key=lambda v: -v[2])
        if not hot: continue
        other = {l: unary_union([tg(t) for t in cu["traces"] if t["layer"] == l and t["net"] != net and len(t["pts"]) > 1] + [padg(p) for p in pads if p["layer"] == l and p["net"] != net]
                                + [Point(v["x"], v["y"]).buffer(v["d"] / 2) for v in cu["vias"] + [dict(v, net="GND") for v in fvias] if v["net"] != net]) for l in ALL}
        for x, y, i in hot[:4]:
            disc = Point(x, y).buffer(VD / 2); allv = [(v["x"], v["y"]) for v in cu["vias"] + fvias]
            own = {l: unary_union([tg(t) for t in cu["traces"] if t["layer"] == l and t["net"] == net and len(t["pts"]) > 1 and tg(t).distance(Point(x, y)) < R + 1]) for l in ALL}
            Ls = [l for l in ALL if not own[l].is_empty and own[l].intersects(disc) and l not in ("inner1",)]
            done = False
            for la in Ls:
                if done: break
                for lb in Ls:
                    if lb == la or lb in ("inner1", "inner4") or done: continue
                    cands = []
                    for cx in np.arange(x - R, x + R + 1e-9, 0.15):
                        for cy in np.arange(y - R, y + R + 1e-9, 0.15):
                            d = math.hypot(cx - x, cy - y)
                            if d < PITCH or d > R: continue
                            g = Point(cx, cy).buffer(VD / 2)
                            if not own[la].contains(g): continue  # the via pad lies on own copper of la
                            if any(math.hypot(cx - vx, cy - vy) < PITCH - 1e-6 for vx, vy in allv): continue
                            if any(g.distance(other[l]) < GAP - 1e-6 for l in ALL): continue
                            cands.append((d, cx, cy))
                    if VERB: print(f"    {net} via ({x},{y}) {i} A: {la}->{lb}: {len(cands)} via sites")
                    for d, cx, cy in sorted(cands)[:12]:
                        got = strap(net, lb, (cx, cy), (x, y), w_need(i / 2))
                        if not got or got[1] < 0.2:
                            if VERB: print(f"      site ({cx:.2f},{cy:.2f}): {'no strap path' if not got else f'lane {got[1]:.2f}'}")
                            continue
                        cu["vias"].append({"x": round(cx, 4), "y": round(cy, 4), "d": VD, "hole": VH, "net": net}); cu["traces"] += got[0]; n_add += 1; done = True
                        print(f"  {net}: via ({x},{y}) carrying {i} A: new via at ({cx:.2f},{cy:.2f}) on {la} copper, {lb} strap {got[1]:.2f} mm wide", flush=True); break
    return n_add
if os.environ.get("MODE") == "stitch":
    tot = 0
    for rnd in range(ROUNDS):
        k = stitch_round(); tot += k; print(f"round {rnd}: {k} stitch vias", flush=True)
        if not k: break
    json.dump(cu, open(CP, "w")); print("stitch vias added", tot); sys.exit(0)
total = 0
for rnd in range(ROUNDS):
    res = power_dc.run(cu, pl, pads); added = 0
    for r in res:
        net = r["net"]
        if net.startswith("SW") or not r.get("over_pieces"): continue
        par = {}
        def find(a):
            while par.setdefault(a, a) != a: par[a] = par[par[a]]; a = par[a]
            return a
        ov = [o for o in r["over_pieces"] if o[0] in LAYERS_OK]
        for l, w, e0, e1, i in ov: par[find((l, e0))] = find((l, e1))
        groups = collections.defaultdict(list)
        for o in ov: groups[find((o[0], o[2]))].append(o)
        for grp in groups.values():
            L = sum(math.dist(o[2], o[3]) for o in grp)
            if L < MINLEN: continue
            deg = collections.Counter([o[2] for o in grp] + [o[3] for o in grp]); ends = [k for k, v in deg.items() if v == 1]
            imax = max(o[4] for o in grp); target = w_need(imax); wold = max(o[1] for o in grp)
            if len(ends) != 2:
                if VERB: print(f"    skip {net} {grp[0][0]} {L:.1f} mm at {wold} carrying {imax}: {len(ends)} ends {ends[:4]}")
                continue
            got = strap(net, grp[0][0], ends[0], ends[1], target)
            if not got or got[1] < max(1.5 * wold, wold + 0.1):
                if VERB: print(f"    skip {net} {grp[0][0]} {ends} {L:.1f} mm at {wold} carrying {imax}: {'no path' if not got else f'lane only {got[1]:.2f}'}")
                continue
            cu["traces"] += got[0]; added += 1
            print(f"  {net} {grp[0][0]}: strap {ends[0]} -> {ends[1]} ({L:.1f} mm chain at {wold} mm carrying {imax} A): lane {got[1]:.2f} mm wide (wanted {target})", flush=True)
    total += added; print(f"round {rnd}: {added} straps", flush=True)
    if not added: break
json.dump(cu, open(CP, "w")); print("straps added", total)
