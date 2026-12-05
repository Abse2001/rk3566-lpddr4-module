# Manufacturing readiness audit — 6 December 2026

**Not ready to release for ordering with the requested OSP finish and existing routing.** This is a manufacturing-rule audit of the current rendered hardware, distinct from prototype functional qualification. No copper or component placement changed in this audit. The circuit/fabrication package remains unchanged; these checks stay in GitHub.

## Confirmed findings and required action

| Finding | Measured evidence | Required action |
|---|---|---|
| OSP conflicts with JLCPCB's published fine-BGA rule | U1: 565 circular pads, diameter 0.219989 mm; U4: 20 pads, 0.208 mm; U6: 153 pads, 0.240 mm. JLC requires ENIG for 0.20–0.25 mm BGA pads. | Specify ENIG before ordering, or obtain a board-specific written manufacturing exception. Changing finish needs no reroute. The user's OSP preference has not been silently changed. |
| Via holes too close to foreign copper/tracks | 694 distinct vias participate in 4,367 offending geometric comparisons under the explicit published rules; minimum measured clearance 0.150 mm versus 0.200 mm. These counts include DDR and other fast interfaces. | Correct local clearances or obtain an explicit board-specific manufacturing exception covering the uploaded files. A native 0.15 mm floor does not establish JLC acceptance. Broad rerouting is outside the protected-route restriction. |
| Some close clearances were introduced by the previous ECO | Baseline: 687 affected vias and 1,617 distinct via/location/net/layer-to-foreign-kind/net relationships. Current: 694 vias and 1,625 relationships. Eight added relationships, none removed under that comparison key. | Review the eight exact locations in baseline-comparison.json, including HDMI control, GPIO14 and the authorized power region. Fixes must preserve protected fast traces and reference copper, then regenerate and recheck board outputs. This audit does not claim those fixes are complete. |

The 4,367 comparison count contains repeated segments and layers; it does **not** mean 4,367 independent vias. The 694 count is distinct drilled via entries. Per-type counts overlap: 664 vias are involved in track cases, 98 in inner-layer via-copper cases, and five in plane cases. Only five plane comparisons occur, so enlarging plane antipads cannot resolve the whole problem.

JLC's explicit rules applied here are inner-layer hole-to-foreign-copper clearance >=0.20 mm, and via-hole-to-track clearance >=0.20 mm on any layer. The native checker also flags outer-layer hole-to-pad/via/pour comparisons; those extra comparisons are retained in raw data but excluded from the 4,367 and 694 figures because the cited table does not explicitly extend the same rule to those categories. This audit retains the native polygonal geometry and 0.0001 mm threshold tolerance.

The baseline already had substantial clearance issues. Prior accepted orders for other boards are not approval for this board. Software evidence cannot manufacture a vendor waiver.

## Reviewed warnings that do not establish another spacing defect

All 65 reported overlapping courtyard pairs pass the checked physical-body/pad spacing rules; minimum gap among those pairs is approximately 0.180 mm. CAD courtyard overlap alone is not physical component overlap. A full same-side sweep of 236 components also reports zero pairs below the implemented rules. Chip spacing uses the current size-specific table, including 0.18 mm for 0603/0805 combinations and 0.25/0.35 mm for 1206; SOT/SOT uses 0.40 mm. Package types not listed in the manufacturer table retain the native heuristic and are not claimed as manufacturer-approved. Body dimensions are nominal, not assembly tolerance analysis. The original 65 diagnostics remain visible.

Native connectivity is 237/237 nets complete, with zero failures under its 0.10 mm copper-spacing, edge, hole-spacing and pad-spacing checks. Those passes do not override the separate 0.20 mm via rules.

## Stackup and signal integrity

The existing timing model assumes JLC06121H-1080A, six layers, 1.2 mm. JLC's calculator guide specifies Nan Ya NP-155F for its 4–8 layer calculations. The requested generic FR-4 TG135 designation has not been verified as that exact dielectric construction. No extra material value is being requested from the user; order release must reconcile the chosen manufacturer's stackup and material with the routed impedance targets.

The DDR Er=4.6 result was an assumed sensitivity experiment, not a measured property of this TG135 order and not a confirmed DDR hardware failure. Nominal timing passes at 71.33 ps against 74.49 ps. No DDR reroute is justified solely by the hypothetical Er corner. The existing generic HDMI/DDR simulations remain useful screening evidence; full device compliance and prototype boot/link testing remain distinct from fabrication readiness.

## Reproduce and provenance

From the repository root, with the prepared board and baseline fixtures and Shapely installed:

```sh
python research/hdmi-eco/release-audit/check_manufacturing.py
python research/hdmi-eco/release-audit/compare_baseline.py
```

- `input-hashes.json`: exact current rendered circuit and geometric-input hashes.
- `via-clearance.json`: every close comparison, exact coordinates and classification.
- `baseline-comparison.json`: eight newly introduced relationship locations.
- `courtyard-review.json`: all 65 pairs, footprint sizes, gaps and applied rules.
- `component-spacing.json`: full same-side component sweep result and limitations.
- `bga-finish.json`: rendered BGA pad diameter counts.

Manufacturer sources checked 6 December 2026:

- [JLCPCB PCB capabilities](https://jlcpcb.com/capabilities/pcb-capabilities): BGA finish, inner-layer via-hole clearance, via-hole-to-track clearance, minimum via sizes and via-in-pad process.
- [JLCPCB component spacing](https://jlcpcb.com/help/article/minimum-spacing-for-smd-components): size-specific recommended component spacings.
- [JLCPCB impedance calculator guide](https://jlcpcb.com/help/article/user-guide-to-the-jlcpcb-impedance-calculator): material and copper assumptions.

No order was placed, no fabrication setting was changed, and no vendor was contacted.
