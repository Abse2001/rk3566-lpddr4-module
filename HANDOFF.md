# Experimental 0.20 mm clearance handoff

**Update: the fixed board (`research/all-via-020-experiment/local-fix/copper-g5.json`) clears the seven 0.20 mm failures below and is ready for a small prototype order. Order files and the review of the remaining items: [local-fix/g5-order/ORDER-READINESS.md](research/all-via-020-experiment/local-fix/g5-order/ORDER-READINESS.md). The text below describes the earlier github-handoff-final candidate.**

**Not an all-checks-pass board and not approved for ordering.** The user authorized publishing this experimental GitHub branch with all remaining work recorded. Do not publish it to tscircuit or replace the saved board merely because fabrication export succeeded.

## Which board this is

- Selected candidate: [`github-handoff-final`](research/all-via-020-experiment/spec-hardening/github-handoff-final).
- Complete board/build package, including already generated fabrication files: [board-package.zip](research/all-via-020-experiment/spec-hardening/github-handoff-artifacts/board-package.zip).
- The 15 fabrication files separately: [gerbers.zip](research/all-via-020-experiment/spec-hardening/github-handoff-artifacts/gerbers.zip). **Experimental; do not order yet.**
- Machine-readable results: [screen-summary.json](research/all-via-020-experiment/spec-hardening/github-handoff-final/simulations/screen-summary.json).
- Original board/build dependencies remain unchanged. The repository-root circuit build is the saved design, **not** the selected experimental copper. Use the package above or the candidate generation command below to build this experiment.
- Saved/public v0.1.33 and tag `checkpoint-v0.1.33-before-via-020` remain preserved. Earlier archives are historical checkpoints, not this candidate.
- Requested manufacturing choices: JLCPCB, 1.2 mm FR4 TG135, ENIG. The actual guaranteed dielectric/copper construction and tolerances still require confirmation. ENIG does not change geometric clearances.

## Verified results on this candidate

| Check | Result |
| --- | --- |
| Full native copper/edge/pad/reference-trace DRC | Zero faults with the original native 0.0001 mm numerical tolerance |
| Connectivity | All 237 nets connected |
| Manufacturer-category hole-to-track/inner-copper checks | Zero violations |
| Physical drill spacing, including same-net holes | Zero violations; no duplicate physical holes |
| Static differential matching | All native masks pass |
| DDR timing | PASS |
| Fresh DDR ngspice screens | 146 cases; finite, complete, open model eyes; zero simulation errors |
| Fresh HDMI screens | 48 cases; minimum 49.4869 mV eye height and 72.9167 ps positive width |
| Operating-clock screens | 9 cases with positive model eyes |
| Native pair simulations | 17 pairs; worst modeled crossing skew 5.75 ps |
| D-PHY screening | PASS |
| Assumed material/channel sensitivity | 8 cases PASS; not a guaranteed fabrication/PVT envelope |
| Native reference/power/interface rules | No hard FAIL; warnings remain below |
| Supplemental VDDQ DC | Five explicitly assumed 0.185–0.500 A loads above the declared 0.57 V static floor; not thermal qualification |
| Fabrication export and readback | 15 files; 1,776 traces, 1,393 manual vias, 9 footprint vias, 42 pours; all 1,695 actual pads match exactly |

Actual rendered copper/pads/planes were checked again: seven remaining via-clearance failures, zero basic faults, no opens and no static pair failures. Pad shapes with rounded ends use conservative rectangular bounding envelopes in the native checker. Plane conversion differences are recorded in `rendered-correspondence.json`.

## Failures and work still required

### 1. Seven strict 0.20 mm hole-to-foreign-land clearances

These are real remaining geometric failures. Do not call the board clearance-clean. There are ten failing comparisons across seven vias; the IDs are stable original IDs, not current array positions.

| Original via ID | Net | Minimum gap, mm |
| --- | --- | ---: |
| 909 | CM4_SD_DAT1 | 0.186133 |
| 1023 | VDDA_0V9 | 0.193154 |
| 1024 | VDDA_0V9 | 0.191254 |
| 1102 | CM4_GPIO14 | 0.168617 |
| 1150 | CM4_SCL0 | 0.162000 |
| 1224 | VCCA1V8_PMU | 0.168508 |
| 1295 | CM4_nRPIBOOT | 0.188213 |

See [remaining-clearances.csv](research/all-via-020-experiment/spec-hardening/github-handoff-final/remaining-clearances.csv) and `evaluation.json` for coordinates and comparisons. Existing drills remain 0.15 mm with 0.25 mm lands. Do not shrink holes, delete physical component lands, alter DRC thresholds, or edit abstract pads without making and checking the corresponding real placement change.

### 2. Independent legacy DDR checker is not clean

The repository's `source/route/rk-check.ts` was run using installed `@tscircuit/fanout-solver@0.0.81`. Only its historical import path and Bun JSON loader were adapted; DRC results were also captured. Its Rockchip length masks and 68/68 endpoint connectivity pass, but its DRC reports **135 issues**:

- 35 centerline route-continuity reports, including final via-to-single-pad coordinate discrepancies. Actual pad/annulus connectivity passes the full-board check. Reconcile the exported route representation with physical copper rather than assuming either result proves the other wrong.
- 80 different-net trace-clearance reports.
- 20 trace-to-obstacle reports. Some reports are very small nominal-clearance/coordinate differences; this validator uses 0.000001 mm epsilon while the native checker has 0.0001 mm tolerance. Inspect exact gaps and precise rendered pad obstacles; do not waive reports or loosen thresholds merely to obtain PASS.

The full report is `simulations/rk-check-drc-issues.json`; reproduction and adapter provenance are in `run_rk_check.py` and `simulations/rk-check-adapter.json`. The original DDR identity comparison also intentionally differs from the saved original after previously authorized routing edits; its raw log is retained. A separate candidate identity fixture passes with all 141 authorized DDR trace objects present. This is bookkeeping, not electrical validation. DDR copper in this new candidate is exactly identical to the earlier fully screened 12-via checkpoint (`unchanged-ddr-copper.json`).

### 3. Native warnings remain

- R1: five reference-slot warnings, zero over-limit slots. The nearest reference for inner3 is inner4 GND, 0.115 mm away; inner2 is 0.748 mm away.
- R2: ten differential pairs are coupled side by side for less than the 70% guideline. Several pairs also have unequal member via counts. Generic eyes are not a waiver of coupled-field analysis.
- R3: HDMI pair-to-pair delay is 87.8 ps versus an 86 ps warning guideline/172 ps hard limit; eMMC data/command-to-clock is 33.7 ps versus 25 ps warning/100 ps hard limit. Other group details are in `simulations/rules.json`.
- R4: eleven power nets warn about current/neck/drop estimates; zero native supply failures under the declared load model. Some rails lack native source/load assignments, and actual operating current is not established.
- R5: eleven fast/other-net parallel runs exceed 3 mm with less than 0.20 mm edge gap. Coupled extraction and noise margins remain unqualified.
- R6 passes: no fast-net T branches.

### 4. CAD and assembly review

The rendered circuit retains **65 courtyard overlap errors**. These are not automatically proof of component-body collision, but actual body, assembly and rework clearances must be reviewed; do not suppress them to claim a clean build. It also reports 18 missing-power-pin warnings, 18 missing-ground-pin warnings, 17 underspecified-pin warnings and 5 reference-designator warnings. Inspect the component metadata and actual pin maps. Full diagnostics are saved in `rendered-diagnostics.json`.

Check the actual two CM4 mating connectors, height, alignment, pin mapping, rotations/polarity and supplier assembly capabilities. Recheck live BOM availability and pricing before ordering; historical stock numbers are not current guarantees.

### 5. Electrical and manufacturing signoff still missing

- PCIe TX/RX nominal impedance requires review against Rockchip's 85 ohm differential ±10% requirement; reference clock is 100 ohm ±10%. The separate 0.17 mm width trial was **not** applied to this board. Do not apply one width blindly to coupled and uncoupled sections. See `STATUS.md` and the existing PCIe cross-section/channel reports.
- Obtain actual controller/memory I/O, package and PVT models, plus actual connector, ESD, cable and receiver models. Current eye screens use generic, mainly uncoupled models; they cannot certify HDMI/PCIe/DDR compliance or guarantee a displayed image.
- Confirm JLCPCB's actual 1.2 mm stackup, Er/Df, copper, etch/drill/registration tolerances and via process. TG135 alone does not supply those parameters.
- Qualify dynamic PDN, startup, transient current and thermal behavior. In particular, U7 is TLV75801PDBVR. The illustrative JEDEC thermal calculation gives about 131°C at 0.5 A/25°C ambient and 191°C at 0.5 A/85°C ambient. These are assumed scenarios, not measured board temperatures. Actual load, board thermal resistance and the allowed operating envelope must be established before deciding whether hardware must change.
- Boot/DDR training, firmware configuration and physical CM4 IO-board USB/HDMI/display/link tests remain necessary. Model screens cannot replace a prototype.

## What changed and what was rejected

The earlier checkpoint moved eight capacitors rigidly and repaired their actual rendered placement propagation. Redundant parallel power vias/stubs were removed only after continuity/drill/DC checks. The oscillator fix now keeps Y1 unchanged, relocates its transition, moves PCIe RX-P via 520 by 0.025 mm left and adjusts nearby slow traces. The final I2C routing/ground refill fixes an intermediate PCIe return-slot regression. The eMMC D4 fix recenters via 1327 and removes an unnecessary source-pad overshoot in the neighboring D2 trace, then uses the existing local shove solver. No new DDR geometry was introduced by these last two fixes.

Do not adopt the rejected combined inner2 control bridges: they crossed each other and disconnected VCC_DDR/VCC0V6_DDR/VDD_GPU regions. Plane-aware variants still disconnected supplies. Other single-layer/multilayer attempts were blocked. The large C138 translation, Y1 translation and initial oscillator bypasses also failed checks. Their smaller violation count alone is not acceptance. Trial generators and experimental solver options require independent gates on every output.

## Reproduce and continue

Prerequisites: Python with numpy/scipy/shapely, ngspice, Node/tsx, and the installed tscircuit build dependencies. Existing helpers use `/workspace/rk3566-clearance-sim` for isolated simulation inputs and `/workspace/core/node_modules` for build/validator dependencies. Adjust documented tool paths when moving environments; do not change test masks.

```sh
export PYTHONPATH=/workspace/cm4-hdmi-eco/.python-deps
python research/all-via-020-experiment/prepare_simulation.py research/all-via-020-experiment/spec-hardening/github-handoff-final
python /workspace/rk3566-clearance-sim/source/route/ddr_timing.py /workspace/rk3566-clearance-sim/research/hdmi-eco/si/ddr-board-precision.json
python research/all-via-020-experiment/spec-hardening/run_candidate_screen.py github-handoff-final
python research/all-via-020-experiment/spec-hardening/run_rk_check.py github-handoff-final
# The independent RK check currently FAILS; retain that result.
BOARD_PACKAGE=/workspace/rk3566-handoff-board python research/all-via-020-experiment/make_local_board.py spec-hardening/github-handoff-final
npm --prefix /workspace/rk3566-handoff-board run fabricate
BOARD_PACKAGE=/workspace/rk3566-handoff-board python research/all-via-020-experiment/verify_rendered.py spec-hardening/github-handoff-final
```

After further edits, rerun strict full-board geometry, same-net physical drill spacing, exact rendered pad/copper/plane readback, reference/power rules and affected timing/eye suites. Preserve the failed original identity/independent-check evidence. Keep simulation and solver files in GitHub research, not in the circuit-only package. No ordering approval is implied by this experimental publication.
