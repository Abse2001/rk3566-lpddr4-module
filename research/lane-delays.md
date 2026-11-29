# Lane delays on the module

P and N of every pair are matched on the module (see `pair-delay-final.txt`). Pair to pair and data to clock are matched as far as the board allows; what is left is listed here so the carrier board can compensate (add the missing length to the lanes that arrive early), as the Raspberry Pi CM4 datasheet does in its tables 7 and 8. A negative value means the signal arrives earlier than the reference. mm = outer-layer trace length of the same delay (5.87 ps/mm).

## MIPI DSI data to clock

Reference: MIPI_DSI_TX1_CLK. Worst 33.6 ps (module warn 33.3 ps, limit 66.7 ps).

| Signal | Delay vs reference (ps) | Equivalent length (mm) |
|---|---|---|
| MIPI_DSI_TX1_D0 | -33.5 | -5.71 |
| MIPI_DSI_TX1_D1 | -16.9 | -2.88 |
| MIPI_DSI_TX1_D2 | -10.9 | -1.86 |
| MIPI_DSI_TX1_D3 | +33.6 | +5.73 |

## MIPI CSI data to clock

Reference: MIPI_CSI_RX_CLK1. Worst 4.0 ps (module warn 33.3 ps, limit 66.7 ps).

| Signal | Delay vs reference (ps) | Equivalent length (mm) |
|---|---|---|
| MIPI_CSI_RX_D2 | -2.9 | -0.49 |
| MIPI_CSI_RX_D3 | +4.0 | +0.68 |

## HDMI pair to pair

Reference: longest pair. Worst 80.1 ps (module warn 86 ps, limit 172 ps).

| Signal | Delay vs reference (ps) | Equivalent length (mm) |
|---|---|---|
| HDMI_TX_D0 | -53.1 | -9.05 |
| HDMI_TX_D1 | -16.0 | -2.73 |
| HDMI_TX_D2 | -80.1 | -13.66 |
| HDMI_TX_CLK | +0.0 | +0.00 |

## eMMC data/cmd to clock

Reference: EMMC_CLK. Worst 23.6 ps (module warn 25 ps, limit 100 ps).

| Signal | Delay vs reference (ps) | Equivalent length (mm) |
|---|---|---|
| EMMC_CMD | +21.6 | +3.68 |
| EMMC_D0 | -21.5 | -3.67 |
| EMMC_D1 | -15.8 | -2.69 |
| EMMC_D2 | -8.0 | -1.36 |
| EMMC_D3 | +23.6 | +4.02 |
| EMMC_D4 | -10.4 | -1.77 |
| EMMC_D5 | -21.4 | -3.65 |
| EMMC_D6 | -13.4 | -2.28 |
| EMMC_D7 | +14.2 | +2.42 |

## SD data/cmd to clock

Reference: CM4_SD_CLK. Worst 1.9 ps (module warn 25 ps, limit 100 ps).

| Signal | Delay vs reference (ps) | Equivalent length (mm) |
|---|---|---|
| CM4_SD_CMD | -1.9 | -0.32 |
| CM4_SD_DAT0 | -0.0 | -0.00 |
| CM4_SD_DAT1 | -0.0 | -0.00 |
| CM4_SD_DAT2 | -0.0 | -0.00 |
| CM4_SD_DAT3 | -0.0 | -0.00 |

