# Second part of the placement ECO for the in-spec LPDDR4 block (after eco_ram_shift.py): parts that the new block's
# copper or the placement rules do not allow where they were.
#   U7 (VDDQ LDO), C147 (its input capacitor), C148 (its output capacitor): they sat on the channel-A data traces of
#     the new block. Moved 3.4 mm south-west, the capacitors under the LDO.
#   R1 (LPDDR4 ZQ): after the RAM shift it was inside the 2.6 mm screw-head keep-out of the (0, 0) hole; 0.7 mm south.
#     Neither of its nets (LPDDR4_ZQ0, VCC0V6_DDR) is part of the frozen block.
# Positions found with the rules of eco_return_caps.py (JLCPCB spacing, courtyards, 0.2 mm from fixed copper).
import json, os
D = os.path.dirname(os.path.abspath(__file__))
MOVE = {"U7": dict(x=0.35, y=-15.65, rot=90, layer="top"), "C147": dict(x=-0.45, y=-14.95, rot=180, layer="bottom"),
        "C148": dict(x=2.05, y=-16.35, rot=90, layer="bottom"), "R1": dict(x=1.249, y=-3.412, rot=90, layer="bottom")}
pl = json.load(open(D + "/placement.json"))
for r, p in MOVE.items():
    print(r, {k: pl[r][k] for k in p}, "->", p); pl[r].update(p)
json.dump(pl, open(D + "/placement.json", "w"), indent=0)
