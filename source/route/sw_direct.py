# Switch nodes as short, wide top-layer copper (no vias), and inductor outputs dropped to their plane through a
# via array in the pad. A buck's switch node carries the full inductor current (1-3 A) at MHz edges: through a
# 0.15 mm via it overheats and it radiates from the inner layers next to the fast signals. So:
#   1. every switch-node net loses its copper; it is drawn again on top from the converter pin(s) to the inductor
#      pad, along the path with the most room (Dijkstra on a 0.02 mm grid, cost grows where the copper must narrow),
#      each piece as wide as the room there allows (up to TARGET), never narrower than 0.1 mm;
#   2. the inductor's output pad gets up to NV vias in the pad (JLC fills and caps via-in-pad on 6 layers) to its
#      inner2 island; vias of that net in the switch-node pad are removed;
#   3. slow signals in the way are ripped (listed in RIP_OUT for route.ts); DDR, pairs, supplies and GND never are.
# Usage: COPPER=in.json OUT=out.json RIP_OUT=rip.json python3 sw_direct.py
import json, os, re, math, heapq
import numpy as np, shapely
from shapely.geometry import Point, LineString, box
from shapely.ops import unary_union
from scipy.ndimage import distance_transform_edt
D = os.path.dirname(os.path.abspath(__file__))
cu = json.load(open(os.environ["COPPER"]))
P = json.load(open(D + "/../design/pads.json")); pads, fvias = P["pads"], P["footprintVias"]
GAP, G, VD, VH, NV = 0.1, 0.02, 0.25, 0.15, int(os.environ.get("NV", 6))
SW = {"SW1": ("L1", "VDD_LOGIC", 1.0), "SW2": ("L2", "VDD_GPU", 1.0), "SW3": ("L4", "VCC_DDR", 0.8), "SW4": ("L3", "VDD_NPU", 0.6),
      "SW5": ("L5", "VCC_1V8", 0.8), "SW_CPU": ("L6", "VDD_CPU", 1.2), "SW_3V3": ("L7", "VCC3V3_SYS", 1.0)}
key = lambda x, y: (round(x, 3), round(y, 3))
def locked(n):
    return (n.startswith("DDR_") or n == "GND" or bool(re.match(r"(VCC|VDD|SW)", n))
            or bool(re.search(r"(P|N|_P|_N|DP|DM)(_C)?$", n)) and not re.match(r"(PMIC|SD_PWR|CM4_PCIe_nRST|RESETn)", n))
padg = lambda p: Point(p["x"], p["y"]).buffer(p["w"] / 2, 16) if p["shape"] == "circle" else box(p["x"] - p["w"] / 2, p["y"] - p["h"] / 2, p["x"] + p["w"] / 2, p["y"] + p["h"] / 2)
tg = lambda t: LineString([(q["x"], q["y"]) for q in t["pts"]]).buffer(t["w"] / 2) if len(t["pts"]) > 1 else Point(t["pts"][0]["x"], t["pts"][0]["y"]).buffer(t["w"] / 2)
rip = set(); log = []
# 1. clear the switch nodes, and output-net copper left in the (now switch-node) pad
for sw, (L, out, _) in SW.items():
    cu["traces"] = [t for t in cu["traces"] if t["net"] != sw]; cu["vias"] = [v for v in cu["vias"] if v["net"] != sw]
    sp = next(p for p in pads if p["ref"] == L and p["net"] == sw); g = padg(sp).buffer(0.05)
    cu["vias"] = [v for v in cu["vias"] if not (v["net"] == out and g.contains(Point(v["x"], v["y"])))]
    cu["traces"] = [t for t in cu["traces"] if not (t["net"] == out and t["layer"] == "top" and tg(t).intersects(padg(sp)))]
def route_sw(sw, L, target, only_caps=False):
    # the converter pins first; then (only_caps) each capacitor on the node (bootstrap) on its own thin branch
    pins = [p for p in pads if p["net"] == sw and p["ref"] != L and p["layer"] == "top" and p["ref"].startswith("C") == only_caps]
    if not pins: return
    lp = next(p for p in pads if p["ref"] == L and p["net"] == sw)
    allp = pins + [lp]
    x0 = min(p["x"] - p["w"] for p in allp) - 1.5; x1 = max(p["x"] + p["w"] for p in allp) + 1.5
    y0 = min(p["y"] - p["h"] for p in allp) - 1.5; y1 = max(p["y"] + p["h"] for p in allp) + 1.5
    win = box(x0, y0, x1, y1)
    def obst(soft):
        o = [padg(p) for p in pads if p["layer"] == "top" and p["net"] != sw]
        o += [tg(t) for t in cu["traces"] if t["layer"] == "top" and t["net"] != sw and (soft or locked(t["net"]))]
        o += [Point(v["x"], v["y"]).buffer(v["d"] / 2) for v in cu["vias"] if v["net"] != sw and (soft or locked(v["net"]))]
        o += [Point(v["x"], v["y"]).buffer(v["d"] / 2) for v in fvias]
        # escape lanes: in front of every other pin of the converter near the switch-node pin, a 0.1 mm lane out to
        # 0.7 mm past the pin tip stays free, so that pin can still leave the package
        for p in pads:
            if p["layer"] != "top" or p["net"] == sw or not any(p["ref"] == q["ref"] and math.hypot(p["x"] - q["x"], p["y"] - q["y"]) < 1.6 for q in pins): continue
            cs = [(c["x"], c["y"]) for c in pads if c["ref"] == p["ref"]]; cx, cy = sum(c[0] for c in cs) / len(cs), sum(c[1] for c in cs) / len(cs)
            if p["w"] < p["h"]: dx, dy, ext = 0, (1 if p["y"] > cy else -1), p["h"] / 2 + 0.7
            else: dx, dy, ext = (1 if p["x"] > cx else -1), 0, p["w"] / 2 + 0.7
            if abs(p["w"] - p["h"]) < 1e-3: continue  # round/square balls (BGA-like): no single outward direction
            o.append(LineString([(p["x"], p["y"]), (p["x"] + dx * ext, p["y"] + dy * ext)]).buffer(0.05, cap_style=2))
        return unary_union([g for g in o if g.intersects(win)])
    xs = np.arange(x0, x1, G); ys = np.arange(y0, y1, G); X, Y = np.meshgrid(xs, ys)
    own = unary_union([padg(p) for p in allp])
    best = None
    for soft in (True, False):  # first keep every other net; if that leaves too little room, rip slow signals
        u = obst(soft)
        blocked = shapely.contains_xy(u, X, Y) & ~shapely.contains_xy(own, X, Y)
        dist = distance_transform_edt(~blocked) * G  # distance to the nearest obstacle (cell centres)
        dist[shapely.contains_xy(own, X, Y)] = np.maximum(dist[shapely.contains_xy(own, X, Y)], GAP + 0.05)
        wmax = np.clip(2 * (dist - GAP - 1.5 * G) - 0.01, 0, target)  # grid rounding: keep a margin over GAP
        ok = wmax >= 0.1 - 1e-9
        # Dijkstra from every pin cell to the inductor pad; a step costs its length times how much narrower than
        # target the copper must be there
        src = shapely.contains_xy(unary_union([padg(p) for p in pins]), X, Y); dst = shapely.contains_xy(padg(lp), X, Y)
        cost = np.full(X.shape, np.inf); prev = {}; h = []
        for i, j in zip(*np.nonzero(src)): cost[i, j] = 0; heapq.heappush(h, (0.0, i, j))
        end = None
        while h:
            c, i, j = heapq.heappop(h)
            if c > cost[i, j]: continue
            if dst[i, j]: end = (i, j); break
            for di, dj in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
                ii, jj = i + di, j + dj
                if not (0 <= ii < X.shape[0] and 0 <= jj < X.shape[1]) or not ok[ii, jj]: continue
                pen = 1 + 6 * (1 - wmax[ii, jj] / target) ** 2
                nc = c + math.hypot(di, dj) * G * pen
                if nc < cost[ii, jj]: cost[ii, jj] = nc; prev[(ii, jj)] = (i, j); heapq.heappush(h, (nc, ii, jj))
        if end is None: continue
        path = []; c = end
        while c in prev or not path: path.append(c); c = prev.get(c)
        path = path[::-1]
        narrow = min(wmax[c] for c in path if not (src[c] or dst[c])) if any(not (src[c] or dst[c]) for c in path) else target
        best = (path, wmax, X, Y, soft, u)
        if narrow >= min(0.5, target) - 1e-9 or not soft: break
        log.append(f"{sw}: keeping all nets leaves only {narrow:.2f} mm; ripping slow signals in the way")
    if best is None: log.append(f"{sw}: NO top-layer path"); return
    path, wmax, X, Y, soft, u = best
    # pieces: runs of equal width (0.05 mm steps, rounded down), each simplified
    q = lambda c: max(0.1, math.floor(wmax[c] / 0.05 + 1e-6) * 0.05) if wmax[c] < target else target
    runs = []; cur = [path[0]]
    for c in path[1:]:
        if q(c) != q(cur[-1]): runs.append(cur); cur = [cur[-1], c]
        else: cur.append(c)
    runs.append(cur)
    for r in runs:
        w = round(min(q(c) for c in r[1:] or r), 3)
        pts = [(float(X[c]), float(Y[c])) for c in r]
        simp = [pts[0]]; k = 0
        while k < len(pts) - 1:
            m = len(pts) - 1
            while m > k + 1 and LineString([pts[k], pts[m]]).buffer(w / 2).distance(u) < GAP - 1e-6: m -= 1
            simp.append(pts[m]); k = m
        cu["traces"].append({"pts": [{"x": round(x, 4), "y": round(y, 4)} for x, y in simp], "layer": "top", "w": w, "net": sw})
    # the pin end: the first piece starts inside the pin pad, the last ends inside the inductor pad (both copper)
    mine = unary_union([tg(t) for t in cu["traces"] if t["net"] == sw])
    if not soft:
        for t in cu["traces"]:
            if t["layer"] == "top" and t["net"] != sw and not locked(t["net"]) and tg(t).distance(mine) < GAP - 1e-6: rip.add(t["net"])
        for v in cu["vias"]:
            if v["net"] != sw and not locked(v["net"]) and Point(v["x"], v["y"]).buffer(v["d"] / 2).distance(mine) < GAP - 1e-6: rip.add(v["net"])
    ws = sorted({t["w"] for t in cu["traces"] if t["net"] == sw})
    log.append(f"{sw}: top only, {mine.length / 2:.1f} mm outline/2, widths {ws[0]}-{ws[-1]} mm (target {target})")
for sw, (L, out, target) in SW.items():
    route_sw(sw, L, target); route_sw(sw, L, 0.2, only_caps=True)
cu["traces"] = [t for t in cu["traces"] if t["net"] not in rip]; cu["vias"] = [v for v in cu["vias"] if v["net"] not in rip]
# 2. via arrays in the output pads (then just beside the pad, joined by top copper); slow signals in the way are ripped
PLANE_NETS = {q["net"] for q in json.load(open(D + "/planes.json"))} if os.path.exists(D + "/planes.json") else set()
for sw, (L, out, _) in SW.items():
    if out not in PLANE_NETS: log.append(f"{L} {out}: no plane, left to the router"); continue
    op = next(p for p in pads if p["ref"] == L and p["net"] == out); swp = next(p for p in pads if p["ref"] == L and p["net"] == sw)
    have = [v for v in cu["vias"] if v["net"] == out and padg(op).buffer(0.05).contains(Point(v["x"], v["y"]))]  # only vias in the pad carry its current
    hard = unary_union([tg(t) for t in cu["traces"] if t["net"] != out and locked(t["net"])] + [padg(p) for p in pads if p["net"] != out and p["layer"] == "bottom"]
                       + [Point(v["x"], v["y"]).buffer(v["d"] / 2) for v in cu["vias"] + fvias if v.get("net", "GND") != out and locked(v.get("net", "GND"))])
    top = unary_union([tg(t) for t in cu["traces"] if t["net"] != out and t["layer"] == "top" and locked(t["net"])] + [padg(p) for p in pads if p["net"] != out and p["layer"] == "top"]
                      + [Point(v["x"], v["y"]).buffer(v["d"] / 2) for v in cu["vias"] + fvias if v.get("net", "GND") != out and locked(v.get("net", "GND"))])
    nx, ny = max(1, int((op["w"] - VD) / 0.5) + 1), max(1, int((op["h"] - VD) / 0.5) + 1)
    inpad = [(op["x"] + (a - (nx - 1) / 2) * 0.5, op["y"] + (b - (ny - 1) / 2) * 0.5) for a in range(nx) for b in range(ny)]
    ring = [(op["x"] + dx, op["y"] + dy) for dx in np.arange(-op["w"] / 2 - 0.9, op["w"] / 2 + 0.91, 0.25) for dy in np.arange(-op["h"] / 2 - 0.9, op["h"] / 2 + 0.91, 0.25)
            if not padg(op).buffer(-0.05).contains(Point(op["x"] + dx, op["y"] + dy))]
    away = lambda c: math.hypot(c[0] - swp["x"], c[1] - swp["y"])  # beside the pad: prefer the side away from the switch node
    added = 0; placed = []
    for x, y in inpad + sorted(ring, key=lambda c: (math.hypot(c[0] - op["x"], c[1] - op["y"]) - 0.3 * away(c))):
        if len(have) + added >= NV: break
        g = Point(x, y).buffer(VD / 2)
        if g.distance(hard) < GAP - 1e-6 or any(math.hypot(x - v[0], y - v[1]) < 0.5 for v in placed + [(v["x"], v["y"]) for v in have]): continue
        link = None
        if not padg(op).contains(Point(x, y)):
            q = padg(op).exterior.interpolate(padg(op).exterior.project(Point(x, y)))
            link = LineString([(q.x, q.y), (x, y)])
            if link.length < 1e-3: link = None
            elif link.buffer(0.15).distance(top) < GAP - 1e-6 or g.distance(top) < GAP - 1e-6 or g.distance(padg(swp)) < 0.3: continue
        cu["vias"].append({"x": round(x, 4), "y": round(y, 4), "d": VD, "hole": VH, "net": out}); added += 1; placed.append((x, y))
        if link is not None: cu["traces"].append({"pts": [{"x": round(link.coords[0][0], 4), "y": round(link.coords[0][1], 4)}, {"x": round(x, 4), "y": round(y, 4)}], "layer": "top", "w": 0.3, "net": out})
        for t in cu["traces"]:
            if t["net"] != out and not locked(t["net"]) and (tg(t).distance(g) < GAP - 1e-6 or (link is not None and t["layer"] == "top" and tg(t).distance(link.buffer(0.15)) < GAP - 1e-6)): rip.add(t["net"])
        for v in cu["vias"]:
            if v["net"] != out and not locked(v["net"]) and Point(v["x"], v["y"]).buffer(v["d"] / 2).distance(g) < GAP - 1e-6: rip.add(v["net"])
    log.append(f"{L} {out}: {len(have) + added} vias at the output pad ({added} new)")
cu["traces"] = [t for t in cu["traces"] if t["net"] not in rip]; cu["vias"] = [v for v in cu["vias"] if v["net"] not in rip]
json.dump(cu, open(os.environ["OUT"], "w")); json.dump(sorted(rip), open(os.environ["RIP_OUT"], "w"))
print("\n".join(log)); print("ripped", sorted(rip))
