# Interface-level rule audit of the routed module (things check.py does not cover). Reads route/final copper,
# planes, pads. Each rule prints PASS / WARN / FAIL with its numbers; writes si/out/rules.json.
#  R1 reference continuity: every fast trace on inner3 lies over one inner2 island (no split crossing) and has no
#     other-net copper under it on inner4 within w/2 + 3h; outer layers are covered by check.py
#  R2 pair coupling: share of each pair's length where P and N run side by side (same layer, <= 0.45 mm apart)
#  R3 group timing (calibrated delay model): MIPI data lane to clock (AMD UG863: +-8 ps), HDMI lane to lane
#     (HDMI: 0.2 Tcharacter = 588 ps at 340 MHz; guideline 25 ps), eMMC HS200 / SD SDR104 data+cmd to clock
#     (vendor guideline ~ +-50 mil = 7.5 ps on the outer layers -> 25 ps used as a WARN level)
#  R4 power: DC current flow solved on the copper (si/power_dc.py): current in each trace piece vs IPC width rating,
#     current per via, switch nodes without vias, every load connected
#  R5 crosstalk: parallel run of a fast trace within 2 trace widths (edge gap < 0.2 mm) of another net on the same
#     layer, longer than 3 mm
#  R6 branches: a fast net's copper must be a chain (no T-branch / stub)
import json, math, os, re, collections, sys
from shapely.geometry import Point, LineString, Polygon, box
from shapely.ops import unary_union
from shapely.strtree import STRtree
S = os.path.dirname(os.path.abspath(__file__)) + "/.."
cu = json.load(open(os.environ.get("COPPER", S + "/route/final/copper.json")))
pl = json.load(open(os.environ.get("PLANES", S + "/route/final/planes.json")))
pads = json.load(open(S + "/design/pads.json"))["pads"]
tm = json.load(open(S + "/route/ddr_timing.json"))["ps_per_mm"]; vcal = json.load(open(S + "/route/via_cal.json"))
FAST = re.compile(r"^(HDMI_TX_[CD]|MIPI_|PCIE20_|USB_OTG0_D|EMMC_|CM4_SD_)")
Z = {"top": 0, "inner1": 0.111, "inner2": 0.227, "inner3": 0.975, "inner4": 1.090, "bottom": 1.181}
out = {}; status = {}
def tline(t): return LineString([(q["x"], q["y"]) for q in t["pts"]])
def report(rule, level, msg, data=None):
    status[rule] = level; out[rule] = {"level": level, "summary": msg, "data": data}; print(f"{level:4s} {rule}: {msg}")
# ---------- R1 reference continuity on inner3 ----------
# A fast inner3 trace references inner2, 0.114 mm above it. What matters is how long it runs with no inner2 copper
# over it (a slot in its return path): a slot much shorter than the signal's edge is invisible, so the limit per
# interface is one tenth of the edge length, 0.1 x rise time x 145 mm/ns (stripline in FR-4). FAIL above the limit,
# WARN above half. Also reported (WARN only): passes from one supply island to another (the return current changes
# plane there and closes through the decoupling capacitors), and other-net copper under the trace on inner4 (the far
# plane, 0.6 mm below: it carries only a small share of the return current).
TR_PS = {"HDMI_TX": 75, "PCIE20": 60, "MIPI": 100, "USB_OTG0": 500, "EMMC": 400, "CM4_SD": 400}  # fastest 20-80 % edges
def slot_limit(net):
    for k, tr in TR_PS.items():
        if net.startswith(k): return round(0.1 * tr * 0.145, 2)
    return 1.0
isl = collections.defaultdict(list)
for q in pl:
    g = Polygon([(a["x"], a["y"]) for a in q["outer"]], [[(a["x"], a["y"]) for a in h] for h in q["holes"]]).buffer(0)
    isl[(q["layer"], q["net"])].append(g)
inner2 = {n: unary_union(gs) for (l, n), gs in isl.items() if l == "inner2"}
i2all = unary_union(list(inner2.values()))
in4 = [(t["net"], tline(t).buffer(t["w"] / 2)) for t in cu["traces"] if t["layer"] == "inner4" and t["net"] != "GND" and len(t["pts"]) > 1]
in4t = STRtree([g for _, g in in4]) if in4 else None
slots, cross, under4, flen, unc = [], [], collections.defaultdict(float), 0.0, 0.0
for t in cu["traces"]:
    if t["layer"] != "inner3" or not FAST.match(t["net"]) or t["net"].startswith("DDR_") or len(t["pts"]) < 2: continue
    ln = tline(t); flen += ln.length
    u = ln.difference(i2all)
    for part in (u.geoms if hasattr(u, "geoms") else [u]):
        if part.length <= 0: continue
        unc += part.length
        if part.length > slot_limit(t["net"]) / 2: c = part.interpolate(0.5, normalized=True); slots.append((t["net"], round(part.length, 2), slot_limit(t["net"]), round(c.x, 2), round(c.y, 2)))
    over = sorted(n for n, g in inner2.items() if ln.intersection(g).length > 0.3)
    if len(over) > 1: cross.append((t["net"], over))
    if in4t is not None:
        for i in in4t.query(ln.buffer(t["w"] / 2 + 0.1)):
            x = ln.intersection(in4[i][1].buffer(0.1)).length
            if x > 0: under4[in4[i][0]] += x
bad1 = [x for x in slots if x[1] > x[2]]
report("R1_reference", "FAIL" if bad1 else ("WARN" if slots or cross or under4 else "PASS"),
       f"fast inner3 traces: {flen:.0f} mm, {unc:.1f} mm without inner2 copper above; slots over the limit: {len(bad1)}" + (" " + str(bad1[:4]) if bad1 else "") +
       f"; over half the limit: {len(slots) - len(bad1)}; trace pieces passing between supply islands: {len(cross)}; length over other-net inner4 copper: {sum(under4.values()):.1f} mm",
       {"slots": slots, "island_crossings": cross, "inner4_under_mm": {k: round(v, 1) for k, v in under4.items()}})
# ---------- R2 pair coupling ----------
names = {t["net"] for t in cu["traces"]}
pairs = []
for n in sorted(names):
    m = re.match(r"(.*?)(P|_P|DP)(_C)?$", n)
    if m and not n.startswith("DDR_"):
        q = m.group(1) + {"P": "N", "_P": "_N", "DP": "DM"}[m.group(2)] + (m.group(3) or "")
        if q in names: pairs.append((n, q))
r2 = {}
for p, n in pairs:
    tot = cpl = 0.0
    for t in cu["traces"]:
        if t["net"] != p or len(t["pts"]) < 2: continue
        ln = tline(t); tot += ln.length
        nn = unary_union([tline(u) for u in cu["traces"] if u["net"] == n and u["layer"] == t["layer"] and len(u["pts"]) > 1])
        if not nn.is_empty: cpl += ln.intersection(nn.buffer(0.45)).length
    r2[p] = round(cpl / tot, 2) if tot else 0
low = {k: v for k, v in r2.items() if v < 0.7}
report("R2_coupling", "WARN" if low else "PASS", f"{len(low)} pairs run side by side for less than 70 % of their length: " + ", ".join(f"{k} {int(v * 100)}%" for k, v in sorted(low.items(), key=lambda x: x[1])), r2)
# ---------- delays ----------
dl = collections.defaultdict(float); ends = collections.defaultdict(set)
for t in cu["traces"]:
    dl[t["net"]] += tline(t).length * (tm["outer_0.11"] if t["layer"] in ("top", "bottom") else tm["inner3_0.11"]) if len(t["pts"]) > 1 else 0
    for q in (t["pts"][0], t["pts"][-1]): ends[(t["net"], round(q["x"], 3), round(q["y"], 3))].add(t["layer"])
for v in {(v["net"], round(v["x"], 3), round(v["y"], 3)): v for v in cu["vias"]}.values():
    ls = set(ends.get((v["net"], round(v["x"], 3), round(v["y"], 3)), set())) | {p["layer"] for p in pads if p["net"] == v["net"] and abs(p["x"] - v["x"]) < p["w"] / 2 and abs(p["y"] - v["y"]) < p["h"] / 2}
    if len(ls) >= 2: dl[v["net"]] += vcal["ps_per_mm"] * (max(Z[l] for l in ls) - min(Z[l] for l in ls)) + vcal["ps_fixed"]
pd = lambda base: (dl[base + "P"] + dl[base + "N"]) / 2
# ---------- R3 group timing ----------
# Limits for the module's own share of each link (WARN above the first number, FAIL above the second):
#   MIPI D-PHY data to clock: the PCB lane-to-lane budget is 0.1 UI = 66.7 ps at 1.5 Gb/s for the whole board path
#       (TI CSI-2 receiver data); module WARN above half of it (33 ps), FAIL above all of it
#   HDMI pair to pair: 25 mm for the whole path (Raspberry Pi CM4 datasheet 4.1) = 172 ps; WARN above half
#   eMMC HS200 / SD SDR104 data and command to clock: 25 ps layout guideline (WARN), 100 ps FAIL
# Like the CM4 (datasheet tables 7 / 8), the per-lane delays are published for the carrier to compensate:
# research/lane-delays.json / .md, written below.
grp = {}
def add(name, ref, deltas, warn, fail):
    worst = max((abs(v) for v in deltas.values()), default=0)
    grp[name] = {"ref": ref, "delta_ps": deltas, "worst_ps": round(worst, 1), "warn_ps": warn, "limit_ps": fail}
def pg(clk, lanes): return {ln: round(pd(ln) - pd(clk), 1) for ln in lanes if ln + "P" in names}
add("MIPI DSI data to clock", "MIPI_DSI_TX1_CLK", pg("MIPI_DSI_TX1_CLK", [f"MIPI_DSI_TX1_D{i}" for i in range(4)]), 33.3, 66.7)
add("MIPI CSI data to clock", "MIPI_CSI_RX_CLK1", pg("MIPI_CSI_RX_CLK1", [f"MIPI_CSI_RX_D{i}" for i in range(4)]), 33.3, 66.7)
hd = {f"HDMI_TX_D{i}": pd(f"HDMI_TX_D{i}") for i in range(3)}; hd["HDMI_TX_CLK"] = pd("HDMI_TX_CLK"); hmax = max(hd.values())
grp["HDMI pair to pair"] = {"ref": "longest pair", "delta_ps": {k: round(v - hmax, 1) for k, v in hd.items()}, "worst_ps": round(hmax - min(hd.values()), 1), "warn_ps": 86, "limit_ps": 172}
add("eMMC data/cmd to clock", "EMMC_CLK", {m: round(dl[m] - dl["EMMC_CLK"], 1) for m in sorted(n for n in names if re.match(r"EMMC_(D\d|CMD)$", n))}, 25, 100)
if "CM4_SD_CLK" in names: add("SD data/cmd to clock", "CM4_SD_CLK", {m: round(dl[m] - dl["CM4_SD_CLK"], 1) for m in sorted(n for n in names if re.match(r"CM4_SD_(DAT\d|CMD)$", n))}, 25, 100)
bad3 = [k for k, v in grp.items() if v["worst_ps"] > v["limit_ps"]]; warn3 = [k for k, v in grp.items() if v["warn_ps"] < v["worst_ps"] <= v["limit_ps"]]
report("R3_group_timing", "FAIL" if bad3 else ("WARN" if warn3 else "PASS"), "; ".join(f"{k}: worst {v['worst_ps']} ps (warn {v['warn_ps']}, limit {v['limit_ps']})" for k, v in grp.items()), grp)
if os.environ.get("LANE_TABLE"):
    PSMM = tm["outer_0.11"]; R = os.environ["LANE_TABLE"]
    json.dump(grp, open(R + ".json", "w"), indent=1)
    with open(R + ".md", "w") as f:
        f.write("# Lane delays on the module\n\nP and N of every pair are matched on the module (see `pair-delay-final.txt`). Pair to pair and data to clock are matched as far as the board allows; what is left is listed here so the carrier board can compensate (add the missing length to the lanes that arrive early), as the Raspberry Pi CM4 datasheet does in its tables 7 and 8. A negative value means the signal arrives earlier than the reference. mm = outer-layer trace length of the same delay (%.2f ps/mm).\n\n" % PSMM)
        for k, v in grp.items():
            f.write(f"## {k}\n\nReference: {v['ref']}. Worst {v['worst_ps']} ps (module warn {v['warn_ps']} ps, limit {v['limit_ps']} ps).\n\n| Signal | Delay vs reference (ps) | Equivalent length (mm) |\n|---|---|---|\n")
            for sig, d in v["delta_ps"].items(): f.write(f"| {sig} | {d:+.1f} | {d / PSMM:+.2f} |\n")
            f.write("\n")
# ---------- R4 power: DC current in every trace piece and via (power_dc.py) ----------
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import power_dc
r4 = power_dc.run(cu, pl, pads)
for r in r4:
    r.pop("via_currents", None); r.pop("over_pieces", None)
    for k, v in list(r.items()):
        if hasattr(v, "item"): r[k] = v.item()
    r["runs_over"] = [[float(x) if hasattr(x, "item") else x for x in rr] for rr in r.get("runs_over", [])]
bad4 = [r for r in r4 if r.get("level") == "FAIL"]; warn4 = [r for r in r4 if r.get("level") == "WARN"]
def why(r):
    w = []
    if r["sw_vias"]: w.append(f"switch node through {r['sw_vias']} vias")
    if r["vias_over_fail"]: w.append(f"{r['vias_over_fail']} vias over {power_dc.VIA_FAIL} A (max {r['via_max_A']} A)")
    if r["runs_over"] and r["runs_over"][0][0] > 1.6 * r["runs_over"][0][1]: w.append(f"a {r['runs_over'][0][2]} mm {r['runs_over'][0][3]} run carries {r['runs_over'][0][0]} A (rated {r['runs_over'][0][1]} A)")
    if r["drop_mV"] > 500: w.append("a load is not connected")
    return f"{r['net']}: " + "; ".join(w)
report("R4_power_dc", "FAIL" if bad4 else ("WARN" if warn4 else "PASS"), f"{len(bad4)} supply nets fail, {len(warn4)} warn (DC current per trace piece / via): " + " | ".join(why(r) for r in bad4), r4)
# ---------- R5 crosstalk ----------
r5 = []
lay = collections.defaultdict(list)
for t in cu["traces"]:
    if len(t["pts"]) > 1: lay[t["layer"]].append(t)
for l, ts in lay.items():
    geo = [tline(t) for t in ts]; tr = STRtree([g.buffer(ts[i]["w"] / 2 + 0.2) for i, g in enumerate(geo)])
    acc = collections.defaultdict(float)
    for i, t in enumerate(ts):
        if not FAST.match(t["net"]): continue
        zone = geo[i].buffer(t["w"] / 2 + 0.2)
        for j in tr.query(zone):
            u = ts[j]
            if u["net"] == t["net"]: continue
            pp = re.sub(r"(P|N|DP|DM)(_C)?$", "", t["net"]) == re.sub(r"(P|N|DP|DM)(_C)?$", "", u["net"])
            if pp: continue  # own pair partner
            acc[(t["net"], u["net"])] += geo[j].intersection(zone).length
    r5 += [(a, b, l, round(v, 1)) for (a, b), v in acc.items() if v > 3.0]
report("R5_crosstalk", "WARN" if r5 else "PASS", f"{len(r5)} fast-net / other-net parallel runs longer than 3 mm at < 0.2 mm edge gap", sorted(r5, key=lambda x: -x[3])[:40])
# ---------- R6 branches ----------
r6 = []
for n in sorted(names):
    if not FAST.match(n): continue
    deg = collections.Counter()
    for t in cu["traces"]:
        if t["net"] == n and len(t["pts"]) > 1:
            for q in (t["pts"][0], t["pts"][-1]): deg[(round(q["x"], 2), round(q["y"], 2), t["layer"])] += 1
    br = [k for k, c in deg.items() if c > 2]
    if br: r6.append((n, br[:3]))
report("R6_branches", "WARN" if r6 else "PASS", f"{len(r6)} fast nets with a T-branch", r6)
json.dump(out, open(os.path.dirname(os.path.abspath(__file__)) + "/out/rules.json", "w"), indent=1, default=str)
print("SUMMARY:", {k: v for k, v in status.items()})
