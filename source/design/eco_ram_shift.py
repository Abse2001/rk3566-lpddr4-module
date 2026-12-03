# Placement ECO for the in-spec LPDDR4 block (route/ddr.lane.routed.json, imported by route/ddr_import.py): that block
# was solved with the RAM at RK3566 + (-5.0, 16.75); the board had it at RK3566 + (-4.0, 16.6). U2 and the parts
# that were placed with it move by (-1.00, +0.15) mm, as in the solver's problem (route/ddr.input.json). Nothing
# else moves. Run once on the old placement (it refuses to run twice).
import json, os
D = os.path.dirname(os.path.abspath(__file__))
RK = (15.2, -19.0); OLD = (RK[0] - 4.0, RK[1] + 16.6); NEW = (RK[0] - 5.0, RK[1] + 16.75)
GROUP = ["U2", "R1", "C75", "C95", "C134", "C139", "C140", "C141", "C142", "C143", "C144", "C149", "C150", "C151"]
pl = json.load(open(D + "/placement.json"))
u = pl["U2"]
if abs(u["x"] - NEW[0]) < 1e-6 and abs(u["y"] - NEW[1]) < 1e-6: raise SystemExit("already applied")
assert abs(u["x"] - OLD[0]) < 1e-6 and abs(u["y"] - OLD[1]) < 1e-6, u
dx, dy = NEW[0] - OLD[0], NEW[1] - OLD[1]
for r in GROUP:
    pl[r]["x"] = round(pl[r]["x"] + dx, 4); pl[r]["y"] = round(pl[r]["y"] + dy, 4)
    print(r, pl[r]["x"], pl[r]["y"])
json.dump(pl, open(D + "/placement.json", "w"), indent=0)
