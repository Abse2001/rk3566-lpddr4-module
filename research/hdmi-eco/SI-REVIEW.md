# HDMI ECO signal-integrity review

**New simulation update:** [Computational validation report](validation/REPORT.md) adds a circuit network at the actual diode/via/pad locations, the official CM4IO HDMI0 copper, wideband linear-channel screening, 48 HDMI cases, nine periodic clock cases and 146 all-signal DDR cases. It identifies loading/material sensitivities and explicitly keeps full-board hardware signoff blocked. The earlier generic chain and lumped-loading results below are retained for comparison.

**Status: not approved for ordering.** This review uses the original tests from `Abse2001/rk3566-lpddr4-module`, commit `769ebf594f74d9d05707754cb278d30a4ccfa093` (version 0.1.31), on the actual published board and local HDMI/power ECO. No protected copper has been rerouted. Original test scripts and their limits are retained unchanged.

## Local fixes completed

- SW1 uses a short tapered route with 0.15/0.30/0.60/1.10 mm copper instead of the original 0.10 mm route. Only its obstructing FB1 prefix and the nearby VCC_3V3 via/connections were moved, as explicitly authorized. The VCC_3V3 via moved from world (13.659, -32.754) to (12.625, -33.200).
- SW1's conservative 2.5 A DC model drop decreased from 20.2 mV to 5.9 mV. The power audit now reports **zero FAIL supply nets, 11 WARN**. SW1 retains four short-neck warnings; no long overloaded run remains. This is not thermal characterization at operating temperature.
- Two pre-existing GPIO14/GPIO15 clearance flags were removed by shifting two internal GPIO14 route vertices 0.015 mm in y. No other GPIO route changed.
- The final native whole-board check reports **0 copper-clearance violations; 237/237 nets complete; no edge/hole, via-hole spacing, or pad-spacing violations**. It still exits 1 for its two HDMI chain-model skew flags. The pre-existing 0.15–0.20 mm via-hole-to-copper DFM warnings remain; the agreed 0.15 mm floor is met. The final count is in `si/updated-native-full-check.txt`; these are not all waived by a manufacturing approval.
- All **314 protected trace objects** remain unchanged. Of 1,402 original via geometries, 1,401 remain unchanged and one authorized power via moved. The original DDR, HDMI differential, MIPI, PCIe, USB, eMMC and SD routes were preserved. No reference-plane copper changed within 0.8 mm of those protected traces on inner1, inner2 or inner4. Ten protection/isolation components and two additional vias remain from the HDMI ECO.

## Results available

| Test | Baseline | HDMI ECO | Interpretation |
|---|---|---|---|
| `ddr_timing.py`, actual board precision | Same DDR geometry | PASS | Worst CA_a-to-CK 71.3 ps / 74 ps. This is a calculated timing check, not an IBIS compliance simulation. |
| `ddr_sim.py`, VDDQ=0.6 V, 2112 and 3120 MT/s | DDR unchanged | Completed | Original script samples three single-ended nets and four differential pairs. At 3120 MT/s, sampled single-ended eyes are 352–360 mV and 205–212 ps / 321 ps. This does not test every DDR net or all PVT corners. |
| `pair_delay.py` | All 17 pair timing rows PASS | HDMI CLK 8.75 ps and D1 0.82 ps exceed 0.76 ps | This original chain model sums protection branches as series length and can count a newly connected top pad as a longer series via span. Preserve these flags; they are not full-channel measurements. |
| `pair_sim.py`, original generic drivers | Worst crossing skew 5.47 ps | Worst 14.52 ps, HDMI CLK | These are simulated numbers from the chain approximation, not compliance verdicts. HDMI uses the repository's 3400 Mb/s rate. |
| `dphy_check.py`, 1500 Mb/s | PASS | PASS | MIPI results unchanged. Generic models, module-only path. |
| `rules_check.py` | SW1 FAIL; reference/coupling/timing/crosstalk WARN | No supply FAIL; short-neck and other WARN classes remain | The pre-existing SW1 issue was addressed by the authorized local power ECO. |
| `via_openems.py`, via/ms/sl | Same generic geometry | All three cases completed | Via S11/S21 at 5 GHz: -16.13 / -0.91 dB; microstrip -16.30 / -0.13 dB; stripline -20.45 / -0.09 dB. This is a generic stackup/via cross-check, not a 3D extraction of the complete PCB/protection layout. |

The original Python scripts often exit zero even when their text says FAIL. The report uses the printed verdicts and numbers, not exit code alone.

The R1 reference rule still checks inner2 for inner3 traces; the 1.2 mm stackup document identifies inner4 as the closer reference. Its WARN results therefore require interpretation. R6 only counts certain trace-endpoint branches; its PASS does not mean there are no diode shunts.

## Explicit HDMI branch supplement

`hdmi_loaded_ngspice.py` reuses the original repository's generic main-line/driver/termination models and adds explicit protection branches near the connector. It uses electrically short pi L-C stub sections, maximum diode capacitance 0.32 pF, assumed pad capacitance 0.05 pF and assumed package/ground inductance 2 nH. Illustrative typ/max mismatch cases use 0.25/0.32 pF; these do not bound all production tolerance.

At 3400 Mb/s, matched maximum-capacitance cases reduce eye width:

| Pair | Original model eye width | Loaded model eye width | Original / loaded crossing skew |
|---|---:|---:|---:|
| CLK | 182.4 ps | 170.6 ps | 5.44 / 5.83 ps |
| D0 | 194.1 ps | 176.5 ps | 0.02 / 0.08 ps |
| D1 | 188.2 ps | 176.5 ps | 0.03 / 0.33 ps |
| D2 | 194.1 ps | 182.4 ps | 0.19 / 0.19 ps |

The largest illustrative mismatch-case crossing skew is 7.92 ps on CLK. None of these eye heights or widths is a validated HDMI pass: the generic I/O is not an RK3566 HDMI transmitter/real receiver, and the model lacks extracted branch positions, coupled lines, connector/carrier/cable S-parameters, verified return/package parasitics, PVT corners and an applicable receiver mask.

## Required work

1. **Power characterization:** SW1's local geometry fix is applied and the native DC FAIL is cleared. Short-neck warnings remain. Check actual regulator current, copper temperature and switching behavior on hardware; the DC/IPC screening rule is not a transient or thermal field simulation.
2. **HDMI model/channel validation:** retain original logs, model shunts as branches, and obtain suitable transmitter/receiver and protection/channel data or validate hardware. There is no established need to reroute the original HDMI pair geometry merely to silence the chain model.
3. **Existing diagnostics:** 65 tscircuit courtyard diagnostics remain. No new courtyard diagnostics were introduced. They have not been globally resolved by this ECO.

## Input provenance and precision

`prepare_si.py` translates centered board-data coordinates into the world coordinates expected by the tests, reconstructs keyholed pours as polygons with holes, and adds the ECO pads. Board-data is quantized to 0.001 mm. The preserved ordered solver DDR model is adapted to that precision and compared against actual board copper before simulation.

One pre-existing DDR discrepancy needs explicit disclosure: the published board's ODT_b top trace omits a 0.05 mm triangular jog in the solver path, reducing path length by approximately 0.0414 mm. `ddr-compare-solver-precision-only.txt` retains that mismatch. `ddr-compare-actual-board-model.txt` compares the adapted simulation model against actual copper and reports all 141 DDR trace objects and 112 DDR via geometries identical. It must not be cited as proof that the unmodified solver reference and published board were byte-identical.

The ECO's separate frozen-route check proves no original DDR or differential trace geometry changed between the published baseline and this ECO. The clean circuit package mirrors every transitive source dependency used in the validated build; `si/circuit-package-manifest.json` records their hashes. Gerber/drill export succeeds with 15 output files; that is not manufacturing approval.

## Files and reproducibility

Original test logs, native JSON results, baseline/ECO inputs, and commands are in `si/`. `run_si.py` records commands and original-script exit codes and isolates baseline/ECO pads and relative model inputs in separate temporary case directories. The ngspice runtime is 44.2. The openEMS run uses Debian openEMS 0.0.35 / CSXCAD 0.6.2 bindings with Python 3.11, NumPy 1.23.5 and Matplotlib 3.7.5; the old bindings require the older NumPy API. No test thresholds were relaxed. All three FDTD cases reached the original 1e-4 energy stopping criterion.

To reproduce the copper ECO from the preserved HDMI-only input: run `power_eco.py`, `gpio_clearance.py`, `clear_surface_fill.py`, `verify_eco.py`, then `write_project.py` in this directory. Build with `npm run build`. Prepare native test inputs with `prepare_si.py`; generate the timing model with `source/route/ddr_timing.py research/hdmi-eco/si/ddr-board-precision.json`, then run `run_si.py`. Python requires NumPy, SciPy and Shapely; ngspice must be on PATH. openEMS uses its separate Python bindings/environment. Preserve the baseline files; do not regenerate them from the edited source.

Simulation code, inputs, logs, solver work and this review belong in GitHub. The circuit source package excludes them and contains only board/build/fabrication dependencies.
