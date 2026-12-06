# Whole-board SI screen: limits, models and what is assumed

Run: `python3 fullsim/lock.py write <name> <copper.json> <pads.json>` once, then `python3 fullsim/run_all.py <name> 4`.
The run refuses a board whose files changed after locking (SHA-256 in `locks/<name>.json`).

## Method
- **Channel**: every copper piece of the net from the board file (`channel.py`, from `research/hdmi-eco/topology_channel.py`):
  branches, via barrels, via stubs and pad pieces kept. Lines are RLGC ladders (2 ps sections).
- **Line values**: 2D finite-difference field solver (`field2d.py`) on the JLC06121H-1080A 1.2 mm stackup, solder mask on
  outer layers. Pairs use odd-mode values where P and N run within 0.4 mm. Check: inner3 0.11 mm gives 52.5 ohm / 6.96 ps/mm
  (repository value 51 ohm / 6.96 ps/mm).
- **Loss**: skin effect with Hammerstad roughness (1 um rms), loss tangent 0.02, evaluated at Nyquist (conservative below it).
- **Eye**: worst-case pattern eye from the pulse response (peak-distortion analysis). This is stricter than any PRBS run.
- **Crosstalk**: every same-layer parallel run of another switching net within 0.5 mm, near-end and far-end coefficients from
  the field solver, the 8 largest aggressors switching together, taken off both eye rails.
- **Verdict**: eye must contain the receiver mask plus a 0.10 UI jitter allowance. Rectangular masks (LPDDR4X, D-PHY, CMOS
  thresholds) at one Vref; HDMI and PCIe use their diamond masks (width at the crossing, height in the eye centre).
- **Corners**: typ, weak_heavy and strong_light. LPDDR4X register settings are fixed (assumed Ron 40, DQ ODT 60, CA ODT 60;
  `DDR_RON`/`DDR_ODT`/`DDR_ODT_CA` to change) with +/-10 % ZQ tolerance, plus min/max pin capacitance, slow/fast edges and
  min/max VOH. `sweep_ddr.py` sweeps the settings and data rate on the weakest nets.

## Limits used
| Interface | Limit | Source |
|---|---|---|
| LPDDR4X DQ/DMI/DQS 3120 MT/s | Rx mask 140 mV x 0.22 UI | JEDEC LPDDR4X Rx mask as listed in vendor LPDDR4X datasheets (3200 bin; 4266 bin is 120 mV x 0.25 UI) |
| LPDDR4X CA/CS/CKE/CK | 175 mV x 0.30 UI | same tables, CA Rx mask |
| LPDDR4X levels | VOH 0.5-0.6 x VDDQ, RON 34/40/48, ODT 40-120, CIO 1.8-3.8 pF, CI 2.3-4.3 pF, CI(CS/CKE) 1.1-3.1 pF, SRQse 3-9 V/ns | Samsung LPDDR4X datasheet (K4UCE3Q4AB, same family as K4U6E3S4AA), Table 40 and MR settings |
| HDMI <= 3.4 Gb/s | TP1 eye 400 mV x 0.70 UI | HDMI source eye mask as reproduced in ST AN5121 rev 3, Figure 4 |
| HDMI 5.94 Gb/s | TP2_EQ eye 150 mV x 0.40 UI (formula at 5.94 Gb/s) | ST AN5121 Figure 5 |
| HDMI source termination > 3.4 Gb/s | 75-150 ohm differential | ST AN5121 Table 2 |
| MIPI D-PHY HS | +/-70 mV threshold, 0.3 UI setup+hold, VOD 140-270 mV, ZOS 40-62.5 ohm, RX 80-125 ohm | MIPI D-PHY (values also used by `source/si/dphy_check.py`) |
| PCIe 2.0 | RX eye 120 mV x 0.40 UI, TX 0.8-1.2 V diff, -3.5 dB de-emphasis | PCIe Base 2.0 |
| USB 2.0 HS | +/-300 mV eye template | USB 2.0 |
| eMMC HS400 / HS200 1.8 V | VIH 0.65 VCCQ, VIL 0.35 VCCQ at VCCQ 1.7 V, window 0.8 ns (data) | JEDEC eMMC 5.1 |
| SD UHS-I SDR104 1.8 V | VIH 1.27 V, VIL 0.58 V, window 2.2 ns | SD Physical Layer spec |

## Not modelled (why it is a screen, not a sign-off)
- No vendor IBIS for RK3566 or the RAM: I/O is spec-range linear models. Driver non-linearity and SSO/PDN noise are not in it.
- HDMI 5.94 Gb/s: the TP2_EQ mask is meant after the reference cable and equaliser. Here it is applied at TP1 (no cable,
  no EQ), with the official CM4IO carrier copper from the module connector to the HDMI jack.
- MIPI, PCIe, USB, SD: module copper only (the carrier routing for these is not in the repository); SD adds a lumped card load.
- Connector, ESD and jack parasitics are datasheet/typical values, not measured S-parameters.
- Broad-side coupling between layers and plane-gap return paths are not in the field model (rules_check R1 covers references).
