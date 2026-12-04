# Proves the frozen LPDDR4 block is unchanged in a finished board: every DDR_* trace and via of COPPER against the
# reference made from ddr.lane.routed.json (fixed.json, written by fixed.py). Exit 1 on any difference.
# Usage: COPPER=final/copper.json python3 ddr_compare.py
import json, os, sys
from collections import Counter
D = os.path.dirname(os.path.abspath(__file__))
cu = json.load(open(os.environ.get("COPPER", D + "/final/copper.json"))); fx = json.load(open(D + "/fixed.json"))
kt = lambda t: (t["net"], t["layer"], round(t["w"], 4), tuple((round(p["x"], 4), round(p["y"], 4)) for p in t["pts"]))
kv = lambda v: (v["net"], round(v["x"], 4), round(v["y"], 4), v["d"], v["hole"])
ddr = lambda c: (set(kt(t) for t in c["traces"] if t["net"].startswith("DDR_")), set(kv(v) for v in c["vias"] if v["net"].startswith("DDR_")))
(ta, va), (tb, vb) = ddr(fx), ddr(cu)
print(f"reference: {len(ta)} traces, {len(va)} vias on {len({k[0] for k in ta})} nets; board: {len(tb)} traces, {len(vb)} vias")
print(f"traces only in the reference {len(ta - tb)}, only on the board {len(tb - ta)}; vias only in the reference {len(va - vb)}, only on the board {len(vb - va)}")
same = ta == tb and va == vb
print("DDR block:", "IDENTICAL to the frozen reference" if same else "DIFFERENT")
sys.exit(0 if same else 1)
