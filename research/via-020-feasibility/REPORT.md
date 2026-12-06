# Isolated 0.20 mm via-clearance feasibility assessment

**Nine combined candidate moves pass geometry, connectivity and native DC checks.** They are assessment fixtures only: no change to production board data, the published v0.1.33 package, or its fabrication backup has been applied.

The saved revision is additionally protected by Git tag `checkpoint-v0.1.33-before-via-020`, pointing to `1f9b17b7eda8e94718b14db06e49408732aa6560`. This work is on branch `review/via-020-feasibility`.

## Candidates that passed the combined check

Coordinates are the repository's board geometry coordinates in millimetres. Each change retains the via's 0.15 mm drill and 0.25 mm copper diameter. Attached short nonprotected trace endpoints move with the via where listed in assessment.json, and local foreign-net plane antipads are enlarged. These changes are confined outside the protected guard.

| Via index | Net | Current X, Y | Candidate X, Y | Move |
|---:|---|---|---|---:|
| 500 | GND | 26.850, -4.850 | 26.910, -4.850 | 0.060 mm |
| 579 | GND | 8.131, -20.214 | 8.073044, -20.229529 | 0.060 mm |
| 631 | GND | 12.888, -27.984 | 12.848, -28.053282 | 0.080 mm |
| 640 | GND | 35.532, -25.593 | 35.474044, -25.577471 | 0.060 mm |
| 877 | VDDA0V9_IMAGE | 10.750, -34.750 | 10.734471, -34.692044 | 0.060 mm |
| 937 | VDD_LOGIC | 12.650, -30.200 | 12.710, -30.200 | 0.060 mm |
| 1154 | CM4_SCL0 | 0.900, -32.300 | 1.050, -32.300 | 0.150 mm |
| 1185 | CM4_GPIO12 | -1.850, -22.700 | -1.790, -22.700 | 0.060 mm |
| 1365 | GND | 0.150, -16.500 | 0.075, -16.629904 | 0.150 mm |

## Verification of all nine together

- All nine candidate via holes meet the applicable >=0.20 mm hole-to-foreign-copper/track rules.
- Whole-board native check: zero 0.10 mm copper-spacing faults, zero edge/hole/pad-spacing faults, and all 237 nets connected.
- All **319 currently protected trace objects and 273 protected signal via objects** remain identical, covering DDR, HDMI TMDS, MIPI, PCIe, USB, eMMC and SD. This includes current protected branches, not only the 314 original baseline trace objects.
- Plane copper changes intersect the protected 0.8 mm guard with **zero area on all six layers**. Existing holes are retained; newly required clearances are cut locally.
- The repository's unchanged DC solver was run on the saved board and combined candidate. Both have 13 PASS, 11 WARN and zero FAIL supply results. Reported VDDA0V9_IMAGE voltage drop stays 10.0 mV and VDD_LOGIC stays 1.1 mV; maximum via-current metrics stay unchanged at reported precision.
- Original native HDMI chain-skew flags and unequal-via-count warnings remain unchanged. Those warnings are not removed by this work.
- Applicable affected-via count improves **694 -> 685**, with geometric comparisons **4,367 -> 4,340**. Counts contain multiple segments/layers for individual vias.

The 0.8 mm guard is a conservative engineering exclusion, **not a proven electromagnetic interaction boundary**. These checks support low-risk candidates; they do not establish zero change in coupled SI, ground inductance or dynamic PDN response. No new full-channel or full-wave SI signoff is claimed, and the existing generic SI model would not capture every effect of these ground/power changes. Consequently, no candidate is silently promoted to the published or orderable board under a strict zero-SI-impact requirement.

## Remaining groups

| Group | Vias | Finding |
|---|---:|---|
| Protected signal vias | 173 | Excluded from relocation |
| Other vias inside the protected guard | 450 | Excluded to preserve nearby references and return paths |
| Outside guard; isolated candidate passed | 9 | Listed above; combined fixture checked |
| Outside guard; no simple move found | 52 | No passing endpoint-preserving move within the searched 0.25 mm radius; more extensive local routing may still be possible |
| Outside guard; not a simple endpoint move | 10 | Existing trace-interior or pad contacts need a more specific topology-preserving edit |

This is not proof that every remaining clearance is impossible to fix. It identifies the candidates found by a conservative local search while respecting the specified protected routing. Enlarging plane antipads alone cannot resolve the board's many via-to-track conflicts.

## Reproduce

With the prepared saved-board fixtures and Shapely/NumPy/SciPy available, from the repository root:

```sh
python research/via-020-feasibility/assess.py
python research/via-020-feasibility/verify_candidates.py
python research/via-020-feasibility/count_remaining.py
```

`assessment.json` contains classifications for every affected via and exact endpoint changes. `candidate-copper.json` / `candidate-planes.json` are isolated candidate fixtures. `candidate-native-check.txt` and `candidate-verification.json` retain checks and baseline/candidate DC results. No circuit solver, limit or simulation has been changed.
