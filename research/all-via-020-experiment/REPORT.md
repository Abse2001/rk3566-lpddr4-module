# Local 0.20 mm clearance experiment — final candidate si-fix-d

The five previously failing native pair-skew checks are fixed in **si-fix-d**. All 17 pairs now pass the repository's unchanged static timing masks. All 237 nets are connected. Independent checks report zero applicable 0.20 mm via-hole clearance violations, zero physical drill-spacing violations, and zero checked basic copper, edge, pad, or reference-trace errors.

This remains a **local experiment**, not an order release or proof that a manufactured module will boot or display an image. Nothing was pushed to GitHub or tscircuit. The published v0.1.33 backup remains `checkpoint-v0.1.33-before-via-020` at `1f9b17b7eda8e94718b14db06e49408732aa6560`. The saved board/build sources pass their original 38-file preservation guard.

## Repairs since the clearance-only candidate

- CSI D2: made a trace endpoint coincide exactly with its via. A 25 nm rounding seam crossed the native checker's 1 µm coordinate bin and omitted a via attachment from its timing calculation.
- HDMI D1: moved its N connector via 0.025 mm locally, with attached trace ends.
- DSI D2: moved its N connector via 0.006 mm locally, with attached trace ends.
- HDMI clock: added local length compensation to the N trace using the repository's pair tuner. An earlier extra ESD-land spur closed the extreme loading eye; that intermediate candidate was rejected and the spur removed. The existing ESD pad/annulus connection is retained.
- PCIe TX: added an explicit short bottom connection from the existing second N via to the C146 land and approximately 0.384 mm of local P trace compensation using the repository's calibrated-delay tuner. No additional signal vias were introduced.
- Fabrication mapping: assigned the missing CEC source-trace IDs. Without that mapping, the renderer omitted two valid CEC copper traces. The local build now rejects omitted manual traces or component-creation failures.

No native electrical mask, threshold, generic I/O assumption, or original simulation script was relaxed to obtain these results. Solver copies and research utilities remain outside the circuit package.

## Final simulation evidence

| Check | Result |
|---|---|
| Static P/N timing, original calibrated model | 17/17 pass |
| Nominal DDR timing | Pass; worst CA_a-to-CK about 70.77 ps against 74.49 ps |
| Generic DDR PRBS | 146/146 complete, finite, open eyes; smallest 351.69 mV |
| HDMI module plus official CM4IO copper | 48/48 finite, positive eyes, comprising 8 baseline and 40 candidate cases |
| Extreme HDMI clock PRBS at 6 Gb/s, high loading | 7.07 mV eye, 28.65 ps positive width; small margin |
| Periodic clock checks | 9/9 positive; smallest 885.36 mV |
| Native ngspice pair simulation | 17 pairs complete, positive differential eyes; worst crossing skew 6.19 ps |
| Native D-PHY | Pass at the tested 1.5 Gb/s |
| Native power screening | Zero failing supply nets; 11 warnings |
| Additional actual-topology PCIe screening | Finite/open 5 Gb/s generic eye; approximately 4.52 ps crossing skew |

The native static timing model and waveform crossing-skew models calculate different quantities. The independent PCIe topology model increased from about 2.50 to 4.52 ps crossing skew after the static-timing correction, while its generic eye remained open. A static mask pass does not establish equal delay in a coupled, real device channel.

The original `pair_delay.py` DDR identity comparison fails against the old saved DDR geometry: 123 of 141 trace objects intentionally changed in the authorized clearance experiment. That original result and reference are retained. A separate candidate reference passes the same unmodified identity check. Updating the reference is only a geometry bookkeeping check; nominal timing and the 146 PRBS cases provide separate electrical screening.

Some runs were interrupted when accumulated temporary ngspice waveforms filled `/tmp`. Completed old temporary waveforms were removed, and affected DDR/pair/D-PHY runs were repeated successfully with temporary storage under `/workspace`. The interrupted DDR log is retained. The supplementary full-topology transient attempt was stopped; its completed replacement uses the repository's analytical RLGC frequency solver, not a claimed completed transient.

## Warnings and limits that remain

- The extreme 6 Gb/s PRBS clock result has only about 7 mV opening. It is an edge-stress test; actual negotiated HDMI clock waveforms are covered separately. This is not a robust production margin or HDMI compliance result.
- HDMI D1 and DSI D2 static timing passes are close to the 0.76 ps limit. Manufacturing/material variation is not represented by that nominal pass.
- Native reference, coupling, group timing, power and crosstalk checks retain warnings: 10 pairs have less than 70% side-by-side routing, 11 close parallel runs exceed 3 mm, and eMMC exceeds a warning guideline while remaining below the implemented hard limit. Eight pairs have unequal P/N via counts.
- The clearance scope follows the explicit JLC rules used in the previous manufacturing audit: 0.20 mm hole-to-track on every layer and hole-to-foreign-copper on inner layers, plus 0.20 mm physical drill spacing. The native broader report still flags outer-layer hole-to-pad/via/pour gaps below 0.20 mm. Its minimum remains at least 0.15 mm. Therefore this is **not** a claim that every possible hole-to-any-object distance is 0.20 mm.
- The simulations use assumed stackup/material properties and generic drivers, loads and connector parasitics. They lack verified chip I/O/package models, measured connector/cable S-parameters, coupled field extraction and hardware qualification. FR-4 TG135 plus ENIG alone does not identify the modelled dielectric stackup. The unchanged generic EM coupon was not rerun and is not a full-board EM extraction.

## Files and reproduction

- `si-fix-d/copper.json`, `planes.json`: final experimental geometry.
- `si-fix-d/evaluation.json`, `drill-spacing.json`: independent geometry results.
- `si-fix-d/simulations/`: original-script logs, detailed cases, original/candidate DDR references and provenance.
- `si-fix-d/results-summary.json`, `evidence-hashes.json`: checked summary and exact input/output hashes.
- `/workspace/rk3566-experimental-board`: separate board-only source and generated fabrication package. Research scripts are excluded.

From the repository root with Shapely installed:

```sh
PYTHONPATH=/workspace/cm4-hdmi-eco/.python-deps python research/all-via-020-experiment/evaluate.py research/all-via-020-experiment/si-fix-d/copper.json reproduced-final
PYTHONPATH=/workspace/cm4-hdmi-eco/.python-deps python research/all-via-020-experiment/drill_count.py research/all-via-020-experiment/si-fix-d/copper.json /tmp/final-drill-spacing.json
PYTHONPATH=/workspace/cm4-hdmi-eco/.python-deps python research/all-via-020-experiment/prepare_simulation.py research/all-via-020-experiment/si-fix-d
```

The preparation utility creates isolated native simulation inputs at `/workspace/rk3566-clearance-sim`. Run the repository's `ddr_timing.py`, `pair_delay.py`, `pair_sim.py`, `rules_check.py`, `dphy_check.py`, and research DDR/HDMI/periodic-clock scripts there. Preserve the old DDR identity output before invoking `rebaseline_authorized_ddr.py si-fix-d`. `finalize_evidence.py` refuses to summarize missing, incomplete or closed-eye cases.

## Fabrication output verification

The final local renderer generated 24,335 circuit elements and 15 Gerber/drill files. It contains all 1,778 manual traces, 1,396 manual vias, nine footprint vias and 41 plane pieces. Trace/via geometry matches the simulated candidate; the largest net/layer plane symmetric-difference area is approximately 0.0000052 mm². No component-creation errors remain. The 65 diagnostics are courtyard overlaps; these were already reviewed separately as nominal courtyard warnings, not physical placement collisions.

`rendered-correspondence.json` identifies the exact rendered circuit hash. `rendered-checked/` contains the final independent DRC performed on the renderer's actual trace/via and BREP plane output, using those planes directly rather than regenerating them. The separate board archive is for local review, not approval to order.
