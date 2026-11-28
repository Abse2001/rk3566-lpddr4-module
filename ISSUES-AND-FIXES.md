# RK3566 module: issues found and fixes made

A running log of every problem found while finishing the module and what was done about it. Rules for every
fix: general (no special cases for one net or one spot), no relaxed design rules (JLCPCB 6-layer: 0.1/0.1 mm,
0.15/0.25 mm vias, via-in-pad filled and capped; Rockchip LPDDR4 rules), and the routed DDR block is never
changed. All routing-tool fixes are kept local (no pushes, no PRs) until the user says otherwise.

Status legend: **fixed** (done and verified), **in progress**, **open**.

## Placement (`source/design/place.py`)

| # | Issue | Root cause | Fix | Status |
|---|---|---|---|---|
| P1 | The 18 HDMI/MIPI pairs and the PMIC/GPIO nets fought over the strip south-east of the SoC (routing stalled at ~650-2000 conflicts) | The VDD_CPU buck (U4) and its inductor (L6) sat in that corner, right in the pairs' path to J2, with an inner2 island feed running up the east side | U4/L6 moved to the free north-east corner; the VDD_CPU island is fed along the band between the eMMC and the SoC (route.ts island boxes updated) | fixed |
| P2 | 10 of 17 pairs had different P/N via counts (e.g. CSI D3 2/6); ngspice with via pad capacitance showed 4-19 ps skew though the delay check said 0 ps | router let the follower place its own vias; vias counted as 0.6 mm; no check looked at via counts; reroute.py could stack two layer changes on one cell (counted as 2 vias) | via delay calibrated with ngspice (`route/via_cal.py`: 7.1 ps/mm span + 7.7 ps pad); tuner (DELAY=1), pairs.py, pair_delay.py and check.py use it; tuner compensates next to the extra vias; CSI D2 and PCIe TX re-routed with equal vias (`reroute.py PAIR_VIA=1`, exact via count, no stacked vias); routers keep P/N vias together by default; check.py fails on time skew and warns on unequal via counts | ngspice (`route/pair_sim.py`): 9 equal-via pairs 0.0-1.3 ps; 8 unequal-via pairs compensated to 2.6-8.4 ps (was up to 19 ps). Open: re-route those 8 with equal vias |
| P3 | eMMC decoupling caps and CMD/RST/D0 pull-ups were placed near the PMIC, ~30 mm from the eMMC | Same pin-name bug (VCC -> VCC1..) | Same fix as P2 | fixed |
| P4 | tscircuit reported U4 courtyard overlaps | The imported WLCSP-20 footprint carries a 5.2 x 4.9 mm courtyard for a 1.8 x 1.4 mm chip | U4 gets its own footprint (same pads, same nets, verified) with a body + 0.25 mm courtyard | fixed |
| P5 | C97 (VCC_DDR bulk) landed on top-layer DDR traces (DQS1) - a short | Top-side placement did not avoid the routed DDR copper (only the bottom side did) | Top-side parts keep 0.5 mm from DDR top traces and 0.6 mm from its vias | fixed |
| P6 | EMMC_D3 could not route | R8 (pull-up) was placed on the bottom under the eMMC ball field, blocking the via-in-pad an inner 0.5 mm-pitch ball needs | No bottom-side parts under the eMMC ball field | fixed |
| P8 | VCC5V0_SYS, VCC3V3_SYS, VCC_1V8 failed the DC audit | Fixed: routed by `route/route.ts` alone (side tools removed). The last overloaded via (PMIC pin VCC3, 1.2 A) went away when tree branches were priced by the cost of their path back to the source (`TREE_ALPHA`), so the PMIC's north side got its own feed. Audit R4: 0 nets fail (12 warn); VCC3V3_SYS busiest via 0.79 A, 19 mV drop. Design check passes, no shorts |
| P9 | `si/power_dc.py` counted current passing along a trace over a via as via current | Fixed: one node per attached layer, via current = barrel current |
| P10 | `route.ts` wrote a whole wide run at the width of its last (narrow) cell, so wide runs came out thin | Fixed: each run keeps its width, only the step into a narrower cell is narrow |
