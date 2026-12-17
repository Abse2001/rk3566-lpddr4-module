# Order readiness: fixed 0.20 mm board (g5)

Board: `local-fix/copper-g5.json` (locked as `fullsim/locks/g5.json`). No routing was changed for this review.
Published: https://tscircuit.com/abse/rk3566-lpddr4-module **v0.1.47** (latest; see the last sections for what changed since v0.1.40).
v0.1.46 enlarged the U1, U4 and U6 BGA pads to 0.25 mm; v0.1.47 clears every gap those larger pads made tight (last section).
Verdict: **ready for a small prototype order** (e.g. 5 bare / 2 assembled), with the open points listed at the end.

## Order files (this folder)

| File | What |
|---|---|
| `gerbers-g5.zip` | 15 Gerber/drill files of v0.1.47, from the published v0.1.47 circuit with circuit-json-to-gerber 0.0.119 (see the last two sections) |
| `bom.csv` | JLC BOM, 48 lines / 236 parts, includes the HDMI protection parts (D1-D8, U8, Q2) |
| `cpl.csv` | Placement with positions and rotations verified against JLC footprints by `source/fix-pnp.ts`: 236/236 parts |
| `cm4-pinmap.csv` | CM4 pin map; identical to the saved board except pin 151 (CEC now through the Q2 isolation transistor, intended) |

Order settings: JLCPCB, 6 layers, 1.2 mm, stackup JLC06121H-1080A, ENIG, via-in-pad filled and capped.

## Silkscreen (v0.1.40)

Added on top of the checked board; copper, mask, paste and drills are unchanged (`silkscreen/`).

- Branding on both sides: tscircuit logo (5.4 mm top, 6.4 mm bottom) and "RK3566 COMPUTE MODULE" (1.5 / 1.8 mm text).
  The bottom logo is mirrored in the data so it reads correctly from below; bottom text is mirrored by the Gerber export.
  No personal names.
- Pin-1 dots where the footprint had no usable mark: U4, U6 (eMMC; its old mark was 0.08 mm), U7, U8, Q2.
- Polarity dots on the signal pin (cathode, pin 1) of the HDMI ESD diodes D1-D8.
- Pin-1 arrows on J1 and J2 (CM4 connectors, bottom), plus a "1" label beside J2 (no room beside J1).
- Existing marks on U1, U2, U3, U5, Y1 and Q1 were checked to sit at pin 1.
- Rules: all new silkscreen >= 0.15 mm from every pad and >= 0.1 mm from other silkscreen, lines >= 0.15 mm, no new
  silkscreen on exposed copper. Each mark sits closer to its own pin than to any other pad on the board.
- Re-checked on the new Gerbers: copper, mask and paste geometry identical to v0.1.35 (shape XOR 0 mm2 on every layer);
  Gerber short check: 0 shorts on all 6 layers, 1,399 drills = 1,399 design vias.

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

- **Q2 to a JLC basic part** (fewer extended-part fees): 2SK3018 (C194460, extended) replaced by **2N7002W** (C7420322,
  basic). Same SOT-323 footprint and pinout (1 gate, 2 source, 3 drain), no copper change. Q2 is the CEC isolation FET
  (gate 5 V, source SoC CEC, drain HDMI CEC); 60 V / 115 mA is ample. This was the only extended part with an exact
  same-footprint, same-value basic replacement: the other extended lines are chips, connectors, 0201 capacitors (JLC has
  no basic 0201 capacitors), 1008 inductors, HDMI-grade ESD parts, or resistor values (240R ZQ, 1.62k, 1.8k) that are not
  in JLC's basic list.

- **R13 part number**: C5140756 (120 kOhm 0402) no longer exists at LCSC. Replaced by **C25750** (UNI-ROYAL 0402WGF1203TCE, 120 kOhm 1 % 0402, same footprint and value). R13 sets the 1.1 V RAM supply, so the 1 % tolerance is kept.
- **CPL**: positions and rotations come from the rendered board, not the raw placement file (the raw file uses footprint origins; U1 would be 0.03 mm off).

## Open points (accepted for a prototype)

- **PCIe impedance**: data pairs are about 100-109 Ohm (field solver on the real geometry) against Rockchip's 85 Ohm +/-10 %. The PCIe simulation uses that real impedance and passes. Not changed (no rerouting).
- **U7 (0.6 V RAM LDO) temperature**: estimated 35-65 C at room temperature for 50-200 mA; about 90 C worst case inside a warm case. Rated 125 C. Measure on the prototype under a memory stress test.
- **CM4 connector fit**: connector positions and pin map are unchanged from the saved board. Check the XYECONN connector mates with the CM4 IO board on the first prototype.
- Simulations use spec-range models, not Rockchip/Samsung chip models; power-up, PDN noise and firmware memory training are only testable on hardware.
- Native warning classes (pair coupling, parallel runs, eMMC timing guideline) remain as listed in `HANDOFF.md`; none is a hard failure.

## Test points and power LEDs (published as v0.1.43, with verified pick-and-place rotations)

Added without rerouting: only new copper, plus 0.4 mm clearance holes cut in other-net inner planes around each new via
(`testpoints/eco.py` applies it to the v0.1.40 circuit; `testpoints/check-results.txt` has the checks).

- 11 test points, 1.0 mm round pads. Row at the bottom edge on a 2.54 mm grid for a standard clamp/header:
  5V, GND, 1V1 (VCC_DDR), GND, (empty), NPU, 3V3. Standalone: CPU, LOGIC, 0V6 (DDR VDDQ), 1V8, 3V3S. No legal spot
  for VDD_GPU or RESETn (RESET is on CM4 pin 92). Use a clamp with 7 pins or fewer on the row.
- D9 red 0603 LED (C2286) + R49 1k from VCC_3V3: on whenever the module is powered, no firmware needed.
  Cathode via-in-pad (filled). Cathode = left pad (-X, GND). JLC rotation **0** (corrected in v0.1.44; the 180 in
  v0.1.43 would have placed it reversed, see below). Check the polarity mark in JLC's placement preview.
- R50 1k pull-down on CM4 pin 95 (LED_nPWR, GPIO4_C1): the carrier's power LED lights without firmware; firmware can
  still drive the pin high (off) or low (on). Pin 21 (activity LED, GPIO3_B2, VCCIO5 3.3 V) stays firmware-driven.
  Note: GPIO4_C1 is in VCCIO6, supplied by the carrier's GPIO_VREF (pin 78), not a fixed 3.3 V bank.
- Mechanical: new top parts >= 3.08 mm from every mounting-hole centre (M2.5 head radius 2.5); new bottom-side copper
  is only filled, masked vias, >= 3.53 mm from hole centres (standoff ~2.9) and outside J1/J2.
- Checks: copper clearance min 0.110 mm, via hole to copper min 0.210 mm, 0 shorts on all 6 layers, 1408/1408 drills
  match vias (9 new, 0.3 mm), existing copper changed only inside the new clearance holes, new silk >= 0.15 mm from
  pads. Moved: module name text to the top edge; R45 and C23 designators off the new pads.
- BOM/CPL: R49, R50 added to the 1k line (C11702); D9 added (C2286, basic).

## Vector logos, JLC 3D models and D9 rotation fix (published as v0.1.44)

Copper, mask, paste and drills are unchanged: the Gerbers were exported again and compared by geometry (XOR 0.000 mm2 on
all 6 copper layers, both masks and both pastes; drill files identical).

- **D9 placement fix.** v0.1.43's CPL had D9 at 180, which would place the LED reversed (dark, not damaged). Cause:
  `source/fix-pnp.ts` compares where "pin 1" is, and our D9 called the cathode (GND) pad pin 1 while JLC's C2286
  footprint calls the anode pin 1. D9's pins are now labelled the usual way (pin 1 = anode, right pad; pin 2 = cathode,
  left pad on GND); fix-pnp gives 0, and D9 is the only CPL line that changed (`models/pnp-check.txt`, 239 placed parts
  verified, the 11 unverified entries are test-point pads that are not placed). D1-D8 were checked the same way: their
  pin 1 is the HDMI signal and pin 2 GND, matching JLC's numbering.
- **Logos.** Both tscircuit logos were bitmap scanlines (198 strokes of 0.15 mm). They are now filled vector regions
  (`pcb_silkscreen_graphic`) built from the official SVG (`silkscreen/logo.ts`, `silkscreen/ts-logo.svg`): rounded
  square filled, pin-1 dot and "ts" cut out. Same size and place (top 5.4 mm, bottom 6.4 mm mirrored). Printed width and
  cut-outs >= 0.15 mm except a few hundredths of a mm2 at sharp letter corners; 0.150 mm (top) / 0.95 mm (bottom) to the
  nearest pad opening; no silk on openings; silkscreen outside the two logos unchanged. Preview:
  `silkscreen/preview-vector-logo.png`.
- **3D models.** Every placed part now has its JLCPCB/EasyEDA model (239 of 239). Added 219: R49, R50, D9 (had none),
  D1-D8, U8, Q2 (showed as boxes) and 206 resistors/capacitors (had generic models). Orientation comes from fitting the
  JLC footprint's pads onto ours (by pin number for polarised parts), `models/apply.ts`, results in
  `models/model-placements.txt`. EasyEDA has no data for C2903663 (0201 capacitor, 79 places) or C1555 (C71); they use
  the model of C7432760 and C1549, JLC capacitors with the same body.

## BGA pads 0.25 mm on U1, U4 and U6 (published as v0.1.46)

JLC's engineering question on the order (SMT026121360740_Y5) flagged the small BGA pads. Their "Suggestion 1" was to
enlarge them to 0.25 mm; v0.1.46 makes that change in the design instead of leaving it to an order note.

| Part | Pads | Before | After | Paste (70 % of pad) |
|---|---|---|---|---|
| U1 RK3566 | 565 | 0.22 mm | 0.25 mm | 0.154 -> 0.175 mm |
| U6 eMMC KLM8G1GETF-B041 | 153 | 0.24 mm | 0.25 mm | 0.168 -> 0.175 mm |
| U4 SYR837 (WLCSP-20) | 20 | 0.208 mm | 0.25 mm | 0.146 -> 0.175 mm |

Only those 738 pads and their 738 paste openings change: the published v0.1.45 circuit and v0.1.46 differ in exactly
1,476 `radius` fields. Source: `imports/RK3566.tsx`, `imports/THGBMUG6C1LBAIL.tsx` (footprint `pad0.25mm`) and
`wlcsp20Footprint` in `source/parts.tsx`.

Clearance from these pads to copper of another net (top layer, unconnected balls included):

| | Before | After |
|---|---|---|
| Pad to trace | 0.100 mm | 0.085 mm (41 places under 0.09 mm: 40 under U1, 1 under U4) |
| Pad to via copper | 0.150 mm | 0.130 mm |
| Pad to pad | 0.180 mm | 0.150 mm |
| Via drill to pad | 0.200 mm | 0.180 mm |

No overlaps (no shorts). Pad-to-trace and drill-to-pad are now below this board's own 0.09 mm / 0.20 mm targets; these
are the values JLC proposed in Suggestion 1. Pictures: `bga-pads-025/before-after-U1.png`, `-U6.png`, `-U4.png` (red
ring = gap under 0.09 mm).

Gerbers: `gerbers-g5.zip` is now v0.1.46. Check of the export: the v0.1.45 circuit re-exported with the same generator
reproduces the previous `gerbers-g5.zip` on all 15 files (drawings compared with aperture numbers resolved to sizes);
v0.1.46 differs from it only by the 738 pads on F_Cu, F_Mask and F_Paste. Silkscreen, inner layers, bottom side and
drills are unchanged. BOM and CPL are unchanged.

Generator warning: circuit-json-to-gerber 0.0.124/0.0.125 writes the paste openings of L1-L6 (`rotated_rect`,
0.7 x 1.4 mm and 0.84 x 1.54 mm) as 0.001 mm dots, i.e. no paste on those inductors. 0.0.119, used for
`gerbers-g5.zip`, writes them correctly. Fab files downloaded from tscircuit.com should be checked for this, or use
`gerbers-g5.zip`.


## BGA clearance after JLC's trace-compensation question (published as v0.1.47)

JLC wrote that trace compensation (about 0.015 mm per trace edge) would bring the 0.085 mm pad-to-trace gaps of
v0.1.46 down to about 0.07 mm, and that they would shift traces and shrink BGA pads where the room was too small.
v0.1.47 makes those changes in the design instead, so they are known and simulated:

1. **Traces nudged** (`bga-clearance-v0147/nudge2.py`): 97 top-layer traces near U1, U2, U4 and U6 moved by at most
   0.045 mm; 2 vias (`moved-vias.json`) moved 0.005 mm with the traces attached to them on every layer. Widths,
   layers, end connections, pads and pours are unchanged. A move is accepted only if no gap it touches gets smaller
   than min(rule, its own value before): copper 0.1 mm, drill hole to other copper 0.2 mm, hole to hole 0.2 mm.
2. **Pads shrunk only where nudging could not clear them** (`padfix.py`, sizes in `pad-sizes.json`): 135 of the 738
   enlarged pads, never below the original size. 15 of them are next to a trace boxed in by a via drill at the
   0.2 mm limit; 120 are within 0.2 mm of another net's via drill (the second row of the v0.1.46 table above).

| Part | Pads shrunk | New sizes | Original | Other pads |
|---|---|---|---|---|
| U1 RK3566 | 123 of 565 | 0.220-0.249 mm | 0.22 mm | 0.25 mm |
| U6 eMMC | 6 of 153 | 0.240-0.249 mm | 0.24 mm | 0.25 mm |
| U4 SYR837 | 6 of 20 | 0.208-0.248 mm | 0.208 mm | 0.25 mm |

Paste stays 70 % of each pad. Checks (scripts in `bga-clearance-v0147/`):

| Check | v0.1.45 | v0.1.46 | v0.1.47 |
|---|---|---|---|
| Copper of different nets under 0.1 mm, all layers (`drclist.py`) | 4 (0.0999) | 119 | **0** |
| Drill hole under 0.2 mm to other-net copper | 0 | 136 | **0** |
| Drill hole to drill hole under 0.2 mm | 0 | 0 | **0** |
| Nets whose pads are all joined by copper (`netconn.py`) | 238 / 238 | 238 / 238 | **238 / 238** |

The netlist (all `source_*` elements), placement, J1/J2 CM4 connector pads, every non-BGA pad, pours, outline and
holes are identical to v0.1.46. With every pad-to-trace gap at 0.1 mm or more, JLC's compensation leaves at least
0.085 mm. Pictures: `bga-clearance-v0147/before-after-*.png` (left v0.1.46, right v0.1.47, red ring = under 0.1 mm).

Signal integrity: the moved copper is `local-fix/copper-g5-v0147.json` (lock `fullsim/locks/g5v0147.json`, result
`fullsim/results/g5v0147.json`). All 441 cases keep the same pass/fail as g5 run with the same code; the largest change
is 1.3 mV (DQS1_t_b, ~295 mV margin). With the pad-capacitance worst case added on top (+0.02 pF at each end, about
4x the plate estimate for 0.25 mm pads; `si-pad-capacitance-worst-case.json`), the largest change is -4.4 mV
(HDMI 2.0, +52.7 mV left). The only fail is HDMI 1.4 with source termination off, as before.

Gerbers: `gerbers-g5.zip` is v0.1.47 (circuit-json-to-gerber 0.0.119). Against v0.1.46 only F_Cu, F_Mask, F_Paste,
the inner layers and B_Cu (traces of the 2 moved vias) and the via drill file change; silkscreen, outline, bottom
mask and paste and the NPTH drill are identical. BOM and CPL are unchanged.

Source note: the published dist circuit is the build of record. The `imports/` footprints still give one pad size per
part (0.25 mm) and do not carry the 135 per-pad sizes or the nudged traces.
