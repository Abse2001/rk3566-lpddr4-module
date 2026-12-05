# Computational validation report

**Overall: hardware signoff BLOCKED.** The new simulations have been added and run. A model eye opening is not an HDMI/JEDEC/PHY compliance verdict, and software cannot establish full functionality of an unbuilt board. No PCB geometry was changed in this update.

## Completed work

- Actual module trace, via barrel/stub and diode-pad junctions are represented as a circuit network. The carrier side uses 368 routed HDMI0 segments from the official CM4IOv5 KiCad files, with its nominal stackup. Connector electrical parasitics and the receiver are explicit assumptions; no cable is modeled.
- The passive linear channel is solved in frequency domain and applied at the exact Fourier tones of a complete periodic PRBS7 pattern. This avoids the very small adaptive timesteps of stiff, short parasitic sections. Skin/dielectric loss, pad spreading and via capacitance are analytical approximations, not coupled field extraction.
- 7 numerical checks passed: tee-branch topology, analytical matched line, passive energy bounds, independent ngspice AC reference and waveform-sampling convergence, including the closed stress corner. These check implementation mathematics, not vendor-model fidelity.
- 48 HDMI loading cases at 3.4 and 6 Gb/s; 9 separate periodic clock cases at 150/340/600 MHz; all 67 routed DDR signal nets and six differential pairs at 2112/3120 MT/s (146 cases); original native pair/D-PHY/power audits; full native geometric/connectivity check; reference calibration topology and carrier connector-grid checks. RZQ is a passive calibration reference and is excluded from driven-signal PRBS claims. RESET is exercised as a fast stress pattern, not its actual operating waveform.

## Findings that prevent an all-pass claim

1. **HDMI stress sensitivity:** 1 case has a non-positive model eye opening. The high-loading 6 Gb/s PRBS clock-pair case is -2.55 mV. It is an over-rate edge-stress pattern, not a normal clock waveform. All periodic clock cases stay open in this generic model. The data lanes stay open across the tested assumptions, but there is no verified receiver mask, jitter budget, cable or full coupled/device model.
2. **DDR material sensitivity:** the nominal inner Er=4.36 case passes CA_a-to-CK at 71.33 ps / 74.49 ps. At assumed Er=4.6 it becomes 75.41 ps, about 0.91 ps over the limit. These Er values are a sensitivity sweep, not guaranteed manufacturing tolerances. Confirm the actual fabrication material envelope before release; do not modify protected DDR based on an unverified material assumption.
3. **Unresolved signoff inputs:** RK3566 HDMI analog transmitter model; Actual receiver/display and cable; ESD5311N-2/TR-ES measured package/device S-parameters; CM4 mating connector and HDMI connector electrical models; Coupled module/carrier full-wave extraction; Guaranteed fabrication material tolerances; RK3566/Samsung memory I/O/package/PVT models; Regulator startup, control-loop and dynamic load/PDN models; Prototype hardware access.
4. **Existing flags remain visible:** original chain-based HDMI skew flags are retained, not relaxed. That chain model serializes branches and differs from the new network model. All 65 courtyard pairs pass the reviewed JLC component-spacing table. Short-neck power warnings remain. A separate manufacturing audit found 694 vias below published hole-to-copper/track rules and an OSP/fine-BGA finish conflict; see [manufacturing audit](../release-audit/REPORT.md). None is silently converted into manufacturing approval.

## 6 Gb/s PRBS model results

| Pair | Baseline nominal eye (mV) | Protected nominal eye (mV) | Minimum tested protected eye (mV) |
|---|---:|---:|---:|
| HDMI_TX_CLK | 452.1 | 410.3 | -2.5 |
| HDMI_TX_D0 | 690.0 | 671.0 | 475.7 |
| HDMI_TX_D1 | 530.9 | 389.6 | 132.4 |
| HDMI_TX_D2 | 689.8 | 524.3 | 343.0 |

The clock row uses PRBS at data-lane bit rates as an edge-stress case. See `operating-clock-results.json` for periodic clock waveforms. The figures have no compliance mask because the correct source/receiver/channel models and limits have not been established.

![Generic model eye diagrams](hdmi-model-eyes.png)

![Assumed loading corners](hdmi-loading-corners.png)

## Whole-board coverage

| Area | Computational evidence | Remaining validation |
|---|---|---|
| Source/model correspondence | PASS: 38 frozen board/build source hashes and actual board-data match | Static input verification only |
| DRC/connectivity | PASS: 0 clearance/edge/hole-spacing/pad-spacing violations; 237/237 nets connected | Manufacturing audit: all 65 courtyard pairs pass reviewed spacing; 694 vias violate published hole-to-copper/track clearance rules; OSP conflicts with fine BGA finish rule. See ../release-audit/REPORT.md |
| HDMI0 TMDS | 48 topology/PCB-loading cases completed; one aggressive clock PRBS stress corner closes | BLOCKED: vendor I/O, coupled extraction, measured connector/device/cable models and applicable mask |
| HDMI clock operation | 9 periodic 150/340/600 MHz waveform cases have positive model eye openings | Generic source; 600 MHz is extra stress; real clock mode depends on firmware |
| HDMI DDC/CEC/HPD and ESD | Native connectivity preserved; selected protection/isolation present | BLOCKED: hardware hot-plug, EDID/CEC behavior, power-state/backfeed and clamp measurements |
| DDR signal routing | 67 signals and 6 differential pairs, 146 generic PRBS cases, all finite/open in model | BLOCKED: actual I/O/package/PVT models and DDR training/stress on hardware |
| DDR material margin | Nominal timing passes; assumed Er=4.6 corner fails CA_a-to-CK | Confirm actual stackup/material bounds; do not treat the assumed corner as a guaranteed fab range |
| DDR calibration references | PASS static values/connections: R2 120R to VCC_DDR; R1 240R to VCC0V6_DDR | Physical resistor values and calibrated PHY behavior not measured |
| MIPI CSI1/DSI1 | Original D-PHY simulation PASS at 1.5 Gb/s | BLOCKED: actual sensor/panel, carrier/FFC channel and link operation |
| PCIe x1 and USB2 | Original generic differential-pair simulations rerun | BLOCKED: actual PHY/receiver/carrier channel, eye/jitter limits and link/enumeration tests |
| eMMC and SD | Original calibrated group-timing audit; eMMC WARN above 25 ps guideline but below 100 ps limit | BLOCKED: device timing/PVT and read/write/boot tests |
| GPIO/I2C/UART/SPI/I2S | Native routed net connectivity checked | BLOCKED: voltage/pinmux/firmware and peripheral functional tests |
| Power | Native DC audit: zero FAIL nets; 11 WARN remain | BLOCKED: startup/sequencing, regulator stability, dynamic PDN/load and thermal measurements |
| 24 MHz/32 kHz clocks | Connectivity only | BLOCKED: oscillator startup/frequency/jitter over operating conditions |
| Carrier mechanics | PASS connector axes and 200-pin longitudinal grid comparison | Mating housing/height/tolerances and assembly fit not established by solder-pad comparison |
| Generic via/stackup FDTD | Prior via/ms/sl openEMS runs completed to 1e-4 energy; unchanged source/model retained | Generic coupon only; not whole-board EM or new-device S-parameters |
| Firmware/boot | No firmware or board-source changes in this simulation update | BLOCKED: CPU regulator/reset GPIO adaptation, boot and memory training |
| Unimplemented carrier interfaces | Ethernet/CAM0/DSI0 are not populated by this module design | Not covered as supported features |

## Reproduce

Install Python dependencies from `../requirements-validation.txt`, install ngspice, and download the [official CM4IO KiCad ZIP](https://datasheets.raspberrypi.com/cm4io/CM4IO-KiCAD.zip). From the repository root:

```sh
python research/hdmi-eco/validate_board.py --carrier-archive /path/to/CM4IO-KiCAD.zip
```

The command intentionally exits **2** when hardware signoff is blocked; execution/implementation errors are separate failures. Original Python checks sometimes exit zero despite printing FAIL, so the summary reads their results rather than exit codes alone. `--report-only` regenerates this report after checking source/model correspondence. `--rerun-fdtd` is optional and requires compatible openEMS/CSXCAD bindings; set `OPENEMS_PYTHON` and their library paths if using a separate environment. The retained prior openEMS coupon runs are unchanged-model evidence, not a fresh whole-board extraction.

All simulations, solver code, logs and this report stay in GitHub under `research/`. The circuit source package remains unchanged and excludes them.

## Model sources and provenance

- [Official Raspberry Pi design files](https://pip.raspberrypi.com/categories/1210-design-files): archive geometry and SHA-256 recorded in `carrier-hdmi.json`.
- [Rockchip RK3566 product documentation](https://www.rock-chips.com/a/en/products/RK35_Series/2021/0113/1274.html): no verified HDMI I/O model was found in the public sources checked.
- [Selected ElecSuper manufacturer datasheet](https://atta.szlcsc.com/upload/public/pdf/source/20250407/DB810745A9D2A411F22D57D9CD3A8BF4.pdf): capacitance values; no verified device/package S-parameter model found in the sources checked.
- Carrier plug/receptacle solder-pad row spacings differ (2.71 vs 3.08 mm). The mechanical check compares mating axes and longitudinal pin pitch, not identical solder-tail positions. Housing fit remains a separate check.
- `model-requirements.json` names missing inputs and every generic substitution. `input-verification.json` binds the fixtures to actual frozen board/build source. Native simulator scripts and thresholds were not changed.
