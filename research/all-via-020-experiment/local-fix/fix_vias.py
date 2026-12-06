"""Move the remaining strict-clearance vias by the smallest step that clears every rule at once.

For each listed via (by position), candidate positions on a fine grid around it are tested against:
  - hole to foreign copper >= 0.2 mm on every layer (pads with the evaluator's shapes, traces, other via lands)
  - via land to foreign copper >= 0.1 mm on every layer (the via exists on every layer)
  - hole to every other drilled hole >= 0.2 mm edge to edge, same net included (physical drill rule)
  - every same-net trace that ends on (or passes through a vertex at) the via has that point moved with it; the
    changed segments must keep >= 0.1 mm to foreign copper and >= 0.2 mm to foreign via holes on their layer.
Margins of MARGIN mm are added to each limit. The smallest displacement that passes wins; nothing else moves.
Usage: python3 fix_vias.py <copper.json> <pads.json> <out copper.json> x,y [x,y ...]
"""
import json, math, sys
from shapely.geometry import Point, LineString, box
from shapely.strtree import STRtree

MARGIN = 0.002   # on the 0.2 mm hole rules (the failing ones)
TOL = 0.0002     # on the 0.1 mm land/trace rules, which much existing copper meets exactly
cu = json.load(open(sys.argv[1])); P = json.load(open(sys.argv[2])); out = sys.argv[3]
targets = [tuple(map(float, a.split(","))) for a in sys.argv[4:]]
LAYERS = ["top", "inner1", "inner2", "inner3", "inner4", "bottom"]

def pad_geom(p):
    return Point(p["x"], p["y"]).buffer(p["w"] / 2, 24) if p["shape"] == "circle" else box(p["x"] - p["w"] / 2, p["y"] - p["h"] / 2, p["x"] + p["w"] / 2, p["y"] + p["h"] / 2)

fvias = [dict(v, net="GND", _fp=True) for v in P["footprintVias"]]

def build(skip_via):
    """Per-layer foreign-copper candidates: (net, geometry, kind, ref)."""
    items = {l: [] for l in LAYERS}
    for p in P["pads"]: items[p["layer"]].append((p["net"], pad_geom(p), "pad", None))
    for i, t in enumerate(cu["traces"]):
        items[t["layer"]].append((t["net"], LineString([(q["x"], q["y"]) for q in t["pts"]]).buffer(t["w"] / 2, 12), "trace", i))
    for i, v in enumerate(cu["vias"] + fvias):
        if i == skip_via: continue
        g = Point(v["x"], v["y"]).buffer(v["d"] / 2, 32)
        for l in LAYERS: items[l].append((v["net"], g, "via", i))
    trees = {l: STRtree([x[1] for x in items[l]]) for l in LAYERS}
    return items, trees

def foreign(net, other):
    return other is None or other != net

def attached(vi):
    v = cu["vias"][vi]; hits = []
    for ti, t in enumerate(cu["traces"]):
        if t["net"] != v["net"]: continue
        for k, q in enumerate(t["pts"]):
            if abs(q["x"] - v["x"]) < 1e-6 and abs(q["y"] - v["y"]) < 1e-6: hits.append((ti, k))
    return hits

def check(vi, x, y, items, trees, hits):
    v = cu["vias"][vi]; net = v["net"]
    hole = Point(x, y).buffer(v["hole"] / 2, 32); land = Point(x, y).buffer(v["d"] / 2, 32)
    worst = []
    for l in LAYERS:
        its = items[l]
        for j in trees[l].query(hole.buffer(0.2 + MARGIN)):
            n, g, kind, ref = its[j]
            if kind == "trace" and any(ref == ti for ti, _ in hits): continue
            if foreign(net, n) and hole.distance(g) < 0.2 + MARGIN: return f"hole-{kind}-{n}-{l}"
        for j in trees[l].query(land.buffer(0.1 + TOL)):
            n, g, kind, ref = its[j]
            if kind == "trace" and any(ref == ti for ti, _ in hits): continue
            if foreign(net, n) and land.distance(g) < 0.1 + TOL: return f"land-{kind}-{n}-{l}"
    for i, o in enumerate(cu["vias"] + fvias):
        if i == vi: continue
        if math.hypot(o["x"] - x, o["y"] - y) - o["hole"] / 2 - v["hole"] / 2 < 0.2 + MARGIN: return f"drill-{o['net']}"
    # moved trace segments
    for ti, k in hits:
        t = cu["traces"][ti]; pts = [(q["x"], q["y"]) for q in t["pts"]]; pts[k] = (x, y)
        segs = [LineString([pts[a], pts[a + 1]]) for a in (k - 1, k) if 0 <= a < len(pts) - 1 and pts[a] != pts[a + 1]]
        for s in segs:
            g = s.buffer(t["w"] / 2, 12)
            for j in trees[t["layer"]].query(g.buffer(0.2 + MARGIN)):
                n, og, kind, ref = items[t["layer"]][j]
                if not foreign(net, n): continue
                if kind == "trace" and ref == ti: continue
                if g.distance(og) < 0.1 + TOL: return f"seg-{kind}-{n}-{t['layer']}"
            for i, o in enumerate(cu["vias"] + fvias):
                if i == vi or not foreign(net, o["net"]): continue
                if Point(o["x"], o["y"]).buffer(o["hole"] / 2, 32).distance(g) < 0.2 + MARGIN: return f"seghole-{o['net']}"
    return True

report = []
for tx, ty in targets:
    vi = min(range(len(cu["vias"])), key=lambda i: math.hypot(cu["vias"][i]["x"] - tx, cu["vias"][i]["y"] - ty))
    v = cu["vias"][vi]; assert math.hypot(v["x"] - tx, v["y"] - ty) < 1e-4, (tx, ty)
    items, trees = build(vi); hits = attached(vi)
    best = None; step = 0.0025; reasons = {}
    cands = sorted(((dx * step, dy * step) for dx in range(-80, 81) for dy in range(-80, 81)), key=lambda d: math.hypot(*d))
    for dx, dy in cands:
        if math.hypot(dx, dy) > 0.2: break
        r = check(vi, v["x"] + dx, v["y"] + dy, items, trees, hits)
        if r is True:
            best = (dx, dy); break
        reasons[r] = reasons.get(r, 0) + 1
    if best is None:
        report.append(dict(via=vi, orig=v.get("_orig_via_index"), net=v["net"], result="NO POSITION within 0.2 mm", reasons=sorted(reasons.items(), key=lambda kv: -kv[1])[:6])); continue
    nx, ny = v["x"] + best[0], v["y"] + best[1]
    for ti, k in hits: cu["traces"][ti]["pts"][k] = {"x": nx, "y": ny}
    v["x"], v["y"] = nx, ny
    report.append(dict(via=vi, orig=v.get("_orig_via_index"), net=v["net"], moved_mm=round(math.hypot(*best), 4), dx=best[0], dy=best[1], traces_moved=len(hits)))
json.dump(cu, open(out, "w"))
for r in report: print(r)
