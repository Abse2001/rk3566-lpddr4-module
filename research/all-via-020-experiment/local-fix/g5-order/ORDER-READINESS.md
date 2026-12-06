# Order readiness: fixed 0.20 mm board (g5)

Board: `local-fix/copper-g5.json` (locked as `fullsim/locks/g5.json`). No routing was changed for this review.
Published: https://tscircuit.com/abse/rk3566-lpddr4-module **v0.1.35** (latest; see `publication/`).
Verdict: **ready for a small prototype order** (e.g. 5 bare / 2 assembled), with the open points listed at the end.

## Order files (this folder)

| File | What |
|---|---|
| `gerbers-g5.zip` | 15 Gerber/drill files built from the g5 circuit (`make_local_board.py local-fix/g5`, `npm run fabricate`) |
| `bom.csv` | JLC BOM, 48 lines / 236 parts, includes the HDMI protection parts (D1-D8, U8, Q2) |
| `cpl.csv` | Placement with positions and rotations verified against JLC footprints by `source/fix-pnp.ts`: 236/236 parts |
| `cm4-pinmap.csv` | CM4 pin map; identical to the saved board except pin 151 (CEC now through the Q2 isolation transistor, intended) |

Order settings: JLCPCB, 6 layers, 1.2 mm, stackup JLC06121H-1080A, ENIG, via-in-pad filled and capped.

## Checks on this board

| Check | Result |
|---|---|
| Rendered board vs fixed copper | PASS: 1,764 traces, 1,390 vias, 9 footprint vias, 53 planes, 1,695 pads match exactly (`readiness/rendered-correspondence.json`) |
| Full DRC on the rendered board, strict 0.20 mm via-hole rule | 0 faults of any kind, 0 open nets, 0 via-clearance failures (`readiness/rendered-evaluation.json`) |
| Second DDR checker `rk-check.ts` (135 reports) | Not real defects, see below |
| Courtyard overlaps (65) | All are pairs of 0201 capacitors on the bottom. Real body test at maximum 0201 size: 0 collisions, smallest body gap 0.27 mm (`readiness/body-collision.json`) |
| JLC assembly spacing (`source/dfm_spacing.py`) | 0 pairs below JLC's table, 0 pads of different parts closer than 0.15 mm |
| Signal simulation (`fullsim/`) | DDR 3120 MT/s (SoC maximum) all 36 data lines pass, min +18 mV; HDMI 1.4 and 2.0 pass; MIPI, PCIe, USB, eMMC, SD pass |
| Parts stock (LCSC, 6 Dec 2026) | All in stock. Lowest: RAM 250, SYR837 464, eMMC 660, RK809 1030 |

### rk-check reports

The checker's input (`source/route/ddr.input.json`) and its centre-line model date from the original DDR route. Measured on the real copper and pads:

- 80 trace-to-trace and 20 trace-to-obstacle reports: actual edge gaps are all >= 0.0999 mm (0.10 mm nominal, coordinate rounding). JLCPCB's 6-layer minimum is 0.09 mm. Several are the two halves of a differential pair, routed 0.10 mm apart by design.
- 35 "disconnected trace" reports: centre-line endpoints that do not sit on the via centre. Physical copper connectivity passes on the rendered board (0 open nets).
- Its length rules (Rockchip RK356x table) and 68/68 connections pass.

## Changes made for ordering

- **R13 part number**: C5140756 (120 kOhm 0402) no longer exists at LCSC. Replaced by **C25750** (UNI-ROYAL 0402WGF1203TCE, 120 kOhm 1 % 0402, same footprint and value). R13 sets the 1.1 V RAM supply, so the 1 % tolerance is kept.
- **CPL**: positions and rotations come from the rendered board, not the raw placement file (the raw file uses footprint origins; U1 would be 0.03 mm off).

## Open points (accepted for a prototype)

- **PCIe impedance**: data pairs are about 100-109 Ohm (field solver on the real geometry) against Rockchip's 85 Ohm +/-10 %. The PCIe simulation uses that real impedance and passes. Not changed (no rerouting).
- **U7 (0.6 V RAM LDO) temperature**: estimated 35-65 C at room temperature for 50-200 mA; about 90 C worst case inside a warm case. Rated 125 C. Measure on the prototype under a memory stress test.
- **CM4 connector fit**: connector positions and pin map are unchanged from the saved board. Check the XYECONN connector mates with the CM4 IO board on the first prototype.
- Simulations use spec-range models, not Rockchip/Samsung chip models; power-up, PDN noise and firmware memory training are only testable on hardware.
- Native warning classes (pair coupling, parallel runs, eMMC timing guideline) remain as listed in `HANDOFF.md`; none is a hard failure.
