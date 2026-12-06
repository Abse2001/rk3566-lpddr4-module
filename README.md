# RK3566 + LPDDR4 compute module (CM4 compatible)

> **Experimental branch:** seven strict 0.20 mm via-clearance failures and independent DDR-checker discrepancies remain. See [HANDOFF.md](HANDOFF.md) for the exact candidate, ready-built experimental package, test results and remaining work. The repository-root circuit build remains the saved design.


**HDMI protection and local power ECO: under review, not approved for ordering.** See [the current SI review](research/hdmi-eco/SI-REVIEW.md). The original status statements and fabrication outputs below predate this change. Use `python scripts/package-circuit.py` to export only board/build/fabrication source dependencies; simulation and solver files remain in GitHub. `npm run fabricate` writes the current Gerber/drill outputs to `dist/fabrication/gerbers/`.

A 6-layer compute module built around the Rockchip RK3566 (U1, LCSC C2943786) and 2 GB of Samsung
K4U6E3S4AA-MGCL LPDDR4X (U2, LCSC C2920249; VDDQ 0.6 V from a TLV75801 LDO, U7). eMMC: Samsung KLM8G1GETF-B041
8 GB (U6, C499918). BOM: $92.81 per board at JLC quantity-1 prices (was $114.63 with the LPDDR4 / Kioxia / Hirose
parts; see `research/cost-down.md`).

****Status: fully routed, fab files generated** (`fab/`, also `fab/tsci/` from `tsci export -f gerbers`).
CM4-compatible: two DF40C-100DP-0.4V-compatible headers (XYECONN XY-100DP-DF40C, LCSC C53200820; check the fit with a CM4 IO board before a large order. Genuine Hirose: C6021443) on the bottom at the CM4 positions; CAM0, DSI0 and Ethernet
are not populated (networking over USB). How it was routed: `ROUTING-PLAYBOOK.md`; issue log: `ISSUES-AND-FIXES.md`.

Full-board checks (`source/check.py`, `source/pairs.py` on `source/route/final/`):

| Check | Result |
|---|---|
| Copper clearance 0.1 mm, all 6 layers (vias on every layer) | 0 violations |
| Copper to edge / holes, via hole spacing, SMD pad to pad 0.15 mm | 0 issues |
| Via hole to other copper | below JLCPCB's 0.2 mm in places (their DFM: "Danger"; accepted on past orders); 4588 spots under 0.2 mm (+306 inside the frozen DDR block), none under the 0.15 mm floor |
| Fast traces over unbroken GND (reference plane) | 0 issues |
| Connectivity (pads, traces, vias, pours) | 236 / 236 nets |
| Differential pairs P/N (0.13 mm, USB 0.25 mm) | 17 / 17 within limit |
| LPDDR4 block | in-spec block (0.1.23; DQS0_a bump in 0.1.24, published as 0.1.25), copper identical to the frozen reference (`source/route/ddr_compare.py`). Delay check (per-layer ps/mm + via barrels, `source/route/ddr_timing.py`): all lines pass, CK/DQS P/N 0.0-0.5 ps. Rockchip plain-length table: all lines pass (DQS0_a P/N 9.3 mil of 12 after its compensation bump, ISSUES D13; delay 0.8 ps of 1.8). ngspice (`ddr_sim.py`, LPDDR4X 0.6 V) P/N crossing skew 0.0-2.8 ps (DQS0_a 2.8), eyes 205-212 ps of 321 ps at 3120 MT/s |
| Interface rules audit (`source/si/rules_check.py`) | no FAIL; eMMC data/cmd to clock worst 33.9 ps (WARN above the 25 ps guideline, limit 100); per-lane delays in `research/lane-delays.md` |
| JLCPCB SMD assembly spacing (`source/dfm_spacing.py`) | 0 pairs below the table (chip-QFN/BGA 1.0 mm, chip-chip 0.15 mm) |
| Silkscreen | lines >= 0.15 mm; text under 1.0 mm dropped (designators on the fab layer) |
| Pick-and-place rotations vs JLCPCB footprints (`source/fix-pnp.ts`) | 226 / 226 verified |

**Ordering (JLCPCB):** 6 layers, **1.2 mm**, stackup **JLC06121H-1080A**, ENIG, via-in-pad filled and capped,
0.15 mm hole / 0.25 mm via, assembly on both sides. Before paying, check part rotations in JLCPCB's
placement preview (especially bottom side, U1, U2, U3, U4 and J1/J2) and stock of the BOM.

Still to verify by hand: RK809 auto-start when GLOBAL_EN rises and the 1.8 V before 3.3 V sequence; eMMC
VDDI capacitor; crystal load capacitors. The tscircuit viewer lists 59 courtyard overlaps: these are the
0201 decoupling capacitors under the BGA (pads 0.18 mm or more apart, above JLCPCB's 0.15 mm).

PCB](pcb.png)

## LPDDR4 block

- All 67 LPDDR4 nets between U1 and U2 are routed (both channels: CA, CS, CKE, ODT, RESET, CK pairs,
  16 DQ, 2 DMI and 2 DQS pairs per channel). They run on three signal layers: top, inner3 and bottom.
- The power and ground balls of both packages are fanned out to their planes. Every ball whose
  neighbours leave room takes a filled via in its own pad; the 0.4 mm perimeter band of the RK3566 fans
  out to vias beside it, outside the strips the DDR breakout uses.

Results from `source/route/rk-check.ts`, in full in `source/route/check-results.txt`:

| Check | Result |
|---|---|
| Connectivity | 68 / 68 |
| Copper clearance at 0.10 mm (JLCPCB 6-layer minimum is 0.09 mm) | 0 issues |
| CK and DQS P/N mismatch (limit 12 mil) | 0.1 to 9.3 mil (DQS0_a 9.3 mil after its 0.166 mm compensation bump on inner3, 0.1.24) |
| CA/CS/CKE/ODT to CK (limit 500 mil) | worst 243 mil |
| DQ/DMI to DQS within a byte (limit 600 mil) | worst 557 mil (BYTE1_b) |
| DQS to CK (limit 1200 mil) | worst 520 mil |
| Vias | 112 in total, 0 to 2 per net |

The limits are the LPDDR4 rules of Rockchip's RK356x high-speed PCB design guide (Table 33).

## Stackup

JLCPCB template **JLC06121H-1080A**, 1.2 mm, FR-4 TG155 (from version 0.1.30; up to 0.1.26 the board was
1.6 mm JLC06161H-1080A, and its pair matching only holds on that stackup):

| Layer | Use | Dielectric to the next layer |
|---|---|---|
| L1 top | DDR signals, both BGAs | 1080 prepreg, 0.0764 mm, Er 3.91 |
| L2 (inner1) | ground | core 0.1 mm, Er 4.36 |
| L3 (inner2) | power | 2116 0.116 mm + 0.5 mm + 2116 0.116 mm |
| L4 (inner3) | DDR signals | core 0.1 mm, Er 4.36 |
| L5 (inner4) | ground | 1080 prepreg, 0.0764 mm |
| L6 bottom | DDR signals | |

All traces are 0.11 mm wide. About 55 ohm on the outer layers (unchanged from 1.6 mm: same 1080 prepreg) and
51 ohm on inner3, which now references inner4 ground through the 0.1 mm core. inner3 is 6.96 ps/mm (6.81 at
1.6 mm) and vias are shorter (1.18 mm barrel), so the differential pairs were re-matched in time for this
stackup (14 tuning bumps on 11 pair members; no other copper changed). CK and DQS pairs have a 0.18 mm gap, about 100 ohm
differential. Rockchip asks for 50 ohm single-ended and 100 ohm differential.

Vias are through vias, 0.15 mm hole and 0.25 mm pad. Many sit in pads, so order them epoxy-filled and capped;
JLCPCB fills via-in-pad free of charge on 6-layer boards.

## Files

- `index.tsx`: the board as a tscircuit project (the package entry point). It places every part from
  `source/design/` and adds the routed copper, vias and planes from `board-data/` as `<pcbtrace>`, `<via>` and
  `<copperpour>` elements. Nothing is autorouted, and the schematic is turned off (drawing 1,324 schematic wires took
  tscircuit over 25 minutes).
- `board-data/`: the routed board as data, written by `bun source/tsx/gen.ts` from
  `source/tsx/board-0.1.30.circuit.json` (the checked 1.2 mm board), split into JSON files of at most 400 kB
  (the tscircuit registry refuses large single files) that `board-data/index.ts` joins back in order. Each piece
  is a `.ts` module holding its data as one JSON string, so TypeScript doesn't build a type for megabytes of literals.
  `tscircuit.config.json` sets `buildCommand` so the tscircuit.com cloud build only builds the circuit and preview
  images: its default CI build also bundles the package as a JS library and a site, which needed ~10 GB of memory
  for this board and failed in the cloud (2.5 GB without it). Each plane's holes are joined to its
  outline by zero-width cuts, since `<copperpour>` takes one outline.
- `source/tsx/compare.py`: compares a render (`bun source/tsx/render.ts`) with the 0.1.25 board. For 0.1.26 every
  trace segment (18,015), via (1,411), pad (within 0.5 um rounding) and trace net (1,733) matches. The planes match
  except two unconnected copper slivers of the 0.1.25 planes (0.11 mm2 each, inner2 VCC_DDR and inner4 GND, touching
  no via or trace), which tscircuit removes as floating copper.
- `imports/`: the RK3566 and LPDDR4 footprints.
- `source/route/ddr.lane.routed.json`: the routed DDR traces, as produced by the negotiated-lane solver.
- `source/route/ddr.input.json`: the routing problem (pads, power fanout, buses and length rules).
- `source/route/power.fanout.json` and `power-fan-v5.ts`: the power fanout and the script that made it.
- `source/route/run-lane.ts`: the routing run. It uses `NegotiatedLaneSolver` from the bus-lanes-solver
  `feat/negotiated-lane-solver` branch with layers top, inner3 and bottom.
- `source/route/rk-check.ts`: the independent check (connectivity, DRC, Rockchip timing).
- `source/route/route.png`: the DDR block by layer (red top, green inner3, blue bottom, grey power fanout).

Rebuild the circuit JSON with `tsci build index.tsx` (about a minute). `bun source/build.tsx` still renders the
board straight from the routing files.
