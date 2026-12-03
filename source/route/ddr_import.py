# Imports a DDR block solved outside this repo (negotiated-lane solver, SRJ-style traces, RK3566 at the origin)
# as the frozen block of the board:
#   - only the traces of the DDR connections are taken (connection_name "DDR_..."); the solver's own power fanout is
#     not: fanout_bga.py and route.ts make the plane drops of the board,
#   - names lose the "DDR_" prefix, the convention of ddr.lane.routed.json (fixed.py adds it again; rk-check.ts,
#     ddr_timing.py and ddr_sim.py use the short names),
#   - known geometry corrections are applied (FIXES below), each checked to change one net by a few microns,
#   - the solver's problem (pads and DDR connections, buses, pairs) becomes ddr.input.json for rk-check.ts.
# Usage: python3 ddr_import.py <solved.routed.json> <fixture.srj.json>
import json, math, os, sys
D = os.path.dirname(os.path.abspath(__file__))
R = json.load(open(sys.argv[1])); F = json.load(open(sys.argv[2]))
short = lambda n: n[4:] if n.startswith("DDR_") else n
# (net, point to replace, points that take its place): DQS1_c_b stepped 5 um towards its partner 0.15 mm below the
# partner's corner, leaving 0.0986 mm between the two (rule 0.1); the step now comes 20 um later (0.113 mm), the
# length is unchanged.
FIXES = [("DDR_DQS1_c_b", (-1.1401, 7.54), [(-1.1451, 7.56), (-1.1401, 7.56)])]
traces = []
for t in R["traces"]:
    n = t["connection_name"]
    if not n.startswith("DDR_"): continue
    r = [dict(p) for p in t["route"]]
    for net, old, new in FIXES:
        if net != n: continue
        k = [i for i, p in enumerate(r) if p["route_type"] == "wire" and abs(p["x"] - old[0]) < 1e-6 and abs(p["y"] - old[1]) < 1e-6]
        assert len(k) == 1, (net, old, k)
        L0 = sum(math.hypot(b["x"] - a["x"], b["y"] - a["y"]) for a, b in zip(r, r[1:]))
        r = r[:k[0]] + [dict(r[k[0]], x=x, y=y) for x, y in new] + r[k[0] + 1:]
        L1 = sum(math.hypot(b["x"] - a["x"], b["y"] - a["y"]) for a, b in zip(r, r[1:]))
        print(f"fix {net} at {old}: length {L0:.4f} -> {L1:.4f} mm")
    traces.append(dict(t, connection_name=short(n), source_trace_id=short(t.get("source_trace_id", n)), route=r))
ddr = {short(c["name"]) for c in F["connections"] if c["name"].startswith("DDR_")}
assert {t["connection_name"] for t in traces} == ddr, "routed nets differ from the problem's DDR connections"
meta = {k: v for k, v in F.items() if k not in ("obstacles", "connections", "buses", "differentialPairs", "traces")}
inp = dict(meta,
           obstacles=[dict(o, connectedTo=[short(c) for c in o["connectedTo"]]) for o in F["obstacles"]],
           connections=[dict(c, name=short(c["name"])) for c in F["connections"] if c["name"].startswith("DDR_")],
           buses=[dict(b, connectionNames=[short(n) for n in b["connectionNames"]]) for b in F.get("buses", [])],
           differentialPairs=[dict(p, connectionNames=[short(n) for n in p["connectionNames"]]) for p in F.get("differentialPairs", [])])
json.dump(inp, open(D + "/ddr.input.json", "w"))
json.dump(dict(inp, traces=traces), open(D + "/ddr.lane.routed.json", "w"))
print("DDR nets", len(ddr), "traces", len(traces), "vias", sum(1 for t in traces for p in t["route"] if p["route_type"] == "via"))
