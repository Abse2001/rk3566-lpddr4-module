# Order readiness: fixed 0.20 mm board (g5)

Board: `local-fix/copper-g5.json` (locked as `fullsim/locks/g5.json`). No routing was changed for this review.
Published: https://tscircuit.com/abse/rk3566-lpddr4-module **v0.1.40** (latest; adds silkscreen only, see `publication/` and the Silkscreen section).
Verdict: **ready for a small prototype order** (e.g. 5 bare / 2 assembled), with the open points listed at the end.

## Order files (this folder)

| File | What |
|---|---|
| `gerbers-g5.zip` | 15 Gerber/drill files built from the g5 circuit plus the silkscreen in `silkscreen/` (`make_local_board.py local-fix/g5`, `npm run fabricate`) |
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
  Cathode via-in-pad (filled). Check the LED polarity mark in JLC's placement preview: cathode is the left pad (-X); JLC rotation 180 (verified by `source/fix-pnp.ts`: 239/239 placed parts).
- R50 1k pull-down on CM4 pin 95 (LED_nPWR, GPIO4_C1): the carrier's power LED lights without firmware; firmware can
  still drive the pin high (off) or low (on). Pin 21 (activity LED, GPIO3_B2, VCCIO5 3.3 V) stays firmware-driven.
  Note: GPIO4_C1 is in VCCIO6, supplied by the carrier's GPIO_VREF (pin 78), not a fixed 3.3 V bank.
- Mechanical: new top parts >= 3.08 mm from every mounting-hole centre (M2.5 head radius 2.5); new bottom-side copper
  is only filled, masked vias, >= 3.53 mm from hole centres (standoff ~2.9) and outside J1/J2.
- Checks: copper clearance min 0.110 mm, via hole to copper min 0.210 mm, 0 shorts on all 6 layers, 1408/1408 drills
  match vias (9 new, 0.3 mm), existing copper changed only inside the new clearance holes, new silk >= 0.15 mm from
  pads. Moved: module name text to the top edge; R45 and C23 designators off the new pads.
- BOM/CPL: R49, R50 added to the 1k line (C11702); D9 added (C2286, basic).
