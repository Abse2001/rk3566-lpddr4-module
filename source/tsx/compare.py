# Compares the TSX render (source/tsx/out.circuit.json) with the published board (index.circuit.json):
# trace segments, vias, pour copper area per layer/net, pads. Prints MATCH or the differences.
import json, sys, collections, os
R = os.path.dirname(os.path.abspath(__file__)) + "/../.."
A = json.load(open(R + "/source/tsx/published-0.1.25.circuit.json")); B = json.load(open(R + "/source/tsx/out.circuit.json"))
def rd(v): return round(v, 4)
def segs(cj):
    s = collections.Counter()
    for t in cj:
        if t["type"] != "pcb_trace": continue
        r = [p for p in t["route"] if p.get("route_type", "wire") == "wire"]
        for a, b in zip(r, r[1:]):
            if a.get("layer") != b.get("layer"): continue
            k = tuple(sorted([(rd(a["x"]), rd(a["y"])), (rd(b["x"]), rd(b["y"]))]))
            if k[0] == k[1]: continue
            s[(a["layer"], rd(a["width"]), k)] += 1
    return s
def vias(cj, routed_only):
    return collections.Counter((rd(v["x"]), rd(v["y"]), rd(v["outer_diameter"]), rd(v["hole_diameter"])) for v in cj if v["type"] == "pcb_via" and not (routed_only and v.get("pcb_component_id")))
def area(ring):
    return abs(sum(p["x"] * q["y"] - q["x"] * p["y"] for p, q in zip(ring, ring[1:] + ring[:1]))) / 2
def pours(cj):
    nn = {e["source_net_id"]: e["name"] for e in cj if e["type"] == "source_net"}
    out = collections.defaultdict(float)
    for p in cj:
        if p["type"] != "pcb_copper_pour": continue
        if p.get("shape") == "brep":
            a = area(p["brep_shape"]["outer_ring"]["vertices"]) - sum(area(r["vertices"]) for r in p["brep_shape"].get("inner_rings", []))
        else:
            a = area(p["points"]) if "points" in p else -1
        out[(p["layer"], nn.get(p.get("source_net_id")))] += a
    return {k: round(v, 3) for k, v in out.items()}
def pads(cj):
    return collections.Counter((p["layer"], rd(p["x"]), rd(p["y"])) for p in cj if p["type"] == "pcb_smtpad")
ok = True
for name, fa, fb in [("trace segments", segs(A), segs(B)), ("vias", vias(A, False), vias(B, False))]:
    d1, d2 = fa - fb, fb - fa
    print(f"{name}: published {sum(fa.values())}, tsx {sum(fb.values())}, missing {sum(d1.values())}, extra {sum(d2.values())}")
    if d1 or d2: ok = False; print("  e.g. missing", list(d1)[:3], "extra", list(d2)[:3])
# pads: nearest match (positions are rounded differently in the two files)
import math
pb_list = [(p["layer"], p["x"], p["y"]) for p in B if p["type"] == "pcb_smtpad"]
grid = collections.defaultdict(list)
for q in pb_list: grid[(q[0], round(q[1], 1), round(q[2], 1))].append(q)
worst = 0
for p in (p for p in A if p["type"] == "pcb_smtpad"):
    cands = [q for dx in (-0.1, 0, 0.1) for dy in (-0.1, 0, 0.1) for q in grid[(p["layer"], round(round(p["x"], 1) + dx, 1), round(round(p["y"], 1) + dy, 1))]]
    worst = max(worst, min((math.hypot(q[1] - p["x"], q[2] - p["y"]) for q in cands), default=99))
print(f"pads: largest offset from the published position {worst * 1000:.3f} um")
if worst > 0.001: ok = False
# nets of the routed copper
def tnets(cj):
    nn = {e["source_net_id"]: e["name"] for e in cj if e["type"] == "source_net"}
    tn = {e["source_trace_id"]: nn.get((e.get("connected_source_net_ids") or [None])[0]) for e in cj if e["type"] == "source_trace"}
    s = collections.Counter()
    for t in cj:
        if t["type"] != "pcb_trace": continue
        r = [p for p in t["route"] if p.get("route_type", "wire") == "wire"]
        s[(tn.get(t.get("source_trace_id")), r[0]["layer"], rd(r[0]["x"]), rd(r[0]["y"]))] += 1
    return s
na, nb = tnets(A), tnets(B)
print(f"traces with the same net: {sum((na & nb).values())} of {sum(na.values())}")
if na != nb: ok = False
pa, pb = pours(A), pours(B)
for k in sorted(set(pa) | set(pb), key=str):
    flag = "" if abs(pa.get(k, 0) - pb.get(k, 0)) < 0.01 else "  <-- DIFF"
    if flag: ok = False
    print(f"pour {k}: published {pa.get(k)}, tsx {pb.get(k)}{flag}")
print("MATCH" if ok else "DIFFERENT")
