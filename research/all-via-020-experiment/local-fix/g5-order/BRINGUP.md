# RK3566 LPDDR4X compute module: boot and software bring-up

This is the guide for booting the module on a CM4 carrier and building its software. It is written for a person or an
agent who has only this package. The complete CM4 connector map (every pin, net, RK3566 ball and GPIO) is in
`cm4-pinmap.csv` next to this file. Every other net is in the published circuit (`dist/index/circuit.json`).

## Short answer

- **No hardware work is needed.** Plug the module into a CM4 carrier and give the carrier 5 V. Nothing on the module
  needs soldering, jumper wires or rework to boot.
- **Software is needed.** No ready-made image exists for this exact module. Build U-Boot and a device tree as described
  below, starting from Pine64's SOQuartz. The SOQuartz is an RK3566 module in the CM4 form factor that mainline Linux
  and U-Boot already support. This module follows the SOQuartz v1.1 schematic, and all 28 of its CM4 GPIO pins use the
  same RK3566 pins as the SOQuartz. The differences are listed below.
- **DDR speed: use Rockchip's 1056 MHz DDR loader (2112 MT/s).** At that speed the full 32-bit LPDDR4X bus passes the
  signal simulation with margin. See "DDR loader" below before using a faster one.

## What the CM4 carrier provides and what it does not

| Carrier feature | Works with this module | Notes |
|---|---|---|
| 5 V power | yes | CM4 pins 77-87. GLOBAL_EN (pin 99) is pulled up to 5 V, so the module starts when 5 V arrives. |
| microSD slot | yes | CM4 SD pins go to RK3566 SDMMC0, which the boot ROM can boot from. SD_PWR_ON is pulled high, so the card has power without software. |
| 40-pin header GPIO, I2C, UART | yes | Bank voltage comes from the carrier on GPIO_VREF (pin 78, RK3566 VCCIO6). |
| HDMI0 | yes | HDMI1 is not connected. |
| USB 2.0 | yes | CM4 USB_P/N/ID go to RK3566 USB_OTG0. VBUS detect is tied high on the module. |
| PCIe (x1, Gen 2) | yes | Reset is GPIO1_B2 and CLKREQ# is GPIO1_B0. |
| DSI1 (4 lanes) and CAM1 (2 lanes) | yes | DSI0 and CAM0 are not connected. |
| Ethernet | **no** | The CM4 Ethernet pins are not connected (no PHY on the module). Use a USB Ethernet adapter. |
| Wi-Fi / Bluetooth | **no** | Not on the module. |
| Fan / RTC on the carrier's I2C | yes, from software | I2C0 of the CM4 (pins 80/82) is RK3566 GPIO0_B3/GPIO0_B4. |

## Boot order and first boot

The RK3566 boot ROM tries SPI flash (none fitted), then eMMC, then the SD card, then USB (maskrom mode).

1. **First boot, from SD.** The eMMC on a new module is blank, so the boot ROM skips it and boots from the SD card.
   Write your image to a microSD card, insert it in the carrier's slot and power on.
2. **Install to eMMC.** From Linux running on the SD card, write the image to the eMMC (find it with `lsblk`; it is the
   8 GB `mmcblk` device that is not the SD card), power off, remove the SD card and power on.
3. **Recovery.** If an eMMC image stops the module from booting, ground nRPIBOOT (CM4 pin 93). On the official CM4 IO
   board, fit the jumper marked for disabling eMMC boot. The pin is connected through 1 kOhm to the eMMC clock, so
   grounding it makes the eMMC fail to answer. The boot ROM then boots from the SD card again, or waits in maskrom
   mode on USB if there is no card. Remove the jumper after recovery.
4. **Maskrom over USB (optional).** With nRPIBOOT grounded and no SD card, the RK3566 waits on USB_OTG0 as a USB
   device. On carriers that expose the CM4 USB port as a device port (the CM4 IO board's micro-USB port is used for
   this on a CM4), `rkdeveloptool` can then write the eMMC from a PC. The SD card method above does not need this.

## Debug console

- UART2 (Rockchip's debug UART) is on CM4 GPIO14 (TX, RK3566 GPIO0_D1) and GPIO15 (RX, RK3566 GPIO0_D0). On a
  standard CM4 carrier these are 40-pin header pins 8 (TX) and 10 (RX), with GND on pin 6.
- 1,500,000 baud, 8N1, at the carrier's GPIO voltage (3.3 V on the CM4 IO board).
- Connect a 3.3 V USB-serial adapter with three jumper wires (no soldering). The boot ROM, DDR loader and U-Boot print
  here, so this is the first thing to watch on a new board.

## Power-up checks (test points)

The module has test pads for its rails: a 2.54 mm row at the bottom edge (5V, GND, 1V1, GND, NPU, 3V3) and single pads
(CPU, LOGIC, 0V6, 1V8, 3V3S). Expected readings once the module is powered:

| Pad | Rail | Expected |
|---|---|---|
| 5V | VCC5V0_SYS (carrier input) | 5.0 V |
| 3V3S | VCC3V3_SYS (SY8113B, feeds the PMIC) | 3.33 V |
| 3V3 | VCC_3V3 (RK809 SWOUT1) | 3.3 V |
| 1V8 | VCC_1V8 (RK809 BUCK5) | 1.8 V |
| 1V1 | VCC_DDR, LPDDR4X VDD2 (RK809 BUCK3, fixed divider) | 1.11 V |
| 0V6 | VCC0V6_DDR, LPDDR4X VDDQ (TLV75801, enabled by VCC_DDR) | 0.60 V |
| LOGIC | VDD_LOGIC (RK809 BUCK1) | 0.9 V |
| CPU | VDD_CPU (SYR837, reset value) | 1.0 V |
| NPU | VDD_NPU (RK809 BUCK4) | 0.9 V once software enables it; it may read 0 V before that |

LEDs: D9 on the module lights from 3.3 V. The carrier's power LED (PI_LED_nPWR, pulled low by R50) lights without
firmware. The carrier's activity LED is Pi_nLED_Activity (RK3566 GPIO3_B2, active low) and needs software.

## Software

### Starting point

- **Linux:** `arch/arm64/boot/dts/rockchip/rk3566-soquartz.dtsi` and `rk3566-soquartz-cm4.dts` (the SOQuartz on the
  CM4 IO board).
- **U-Boot:** the SOQuartz CM4 defconfig and device tree (`soquartz-cm4-rk3566`; check the exact name in your U-Boot
  version).
- **Rockchip binaries (rkbin):** the RK3566 DDR loader and the RK3568/RK3566 BL31 (`bin/rk35/`).

### Differences from the SOQuartz to put in this module's device tree

| Item | This module | Device tree change |
|---|---|---|
| VDD_CPU regulator | Silergy SYR837 (U4) on I2C0, 7-bit address 0x40, VSEL from PMIC_SLEEP, reset voltage 1.0 V. RK860-0 is a register-identical second source. | Replace the SOQuartz VDD_CPU regulator node with `compatible = "silergy,syr827"`, `reg = <0x40>` (fan53555 driver), keeping the same VSEL/suspend selector arrangement as the SOQuartz. |
| PMIC | RK809-5 (U3) on I2C0 at 0x20, interrupt on GPIO0_A3 (active low), PMIC_SLEEP on the RK3566 sleep pin. BUCK3 output is set by a fixed resistor divider (1.11 V). | Same as the SOQuartz RK809 node. Check that each regulator's voltage matches the table above. |
| RAM | 2 GB LPDDR4X, Samsung K4U6E3S4AA-MGCL (U2), 2 channels x 16 bit. VDDQ is 0.6 V from its own LDO (U7), switched on by VCC_DDR; software does not control it. | None in Linux (memory size comes from the loader). Use a DDR loader that supports LPDDR4X. |
| eMMC | Samsung KLM8G1GETF-B041 8 GB (U6), 1.8 V I/O (FLASH_VOL_SEL pulled high), HS400 capable. | Same `sdhci` node as the SOQuartz. Start at HS200 and enable HS400 once it is stable. |
| SD card | SDMMC0, I/O voltage from RK809 LDO5 (VCCIO_SD, 3.3 V / 1.8 V), card power switched by the carrier through SD_PWR_ON (GPIO3_A4, pulled high). | `vqmmc` = LDO5 (as on the SOQuartz). `vmmc` = a fixed regulator enabled by GPIO3_A4, active high. |
| Ethernet | Not fitted. | Disable `gmac1` and the PHY / MDIO nodes. |
| Wi-Fi / Bluetooth (SDIO on SDMMC1) | Not fitted. | Disable `sdmmc1`, the Wi-Fi power sequence and the Bluetooth UART nodes. |
| Carrier reset nEXTRST | CM4 pin 100 = GPIO4_B7, pulled low by 100 kOhm on the module, so devices on the carrier that use it stay in reset until software drives it high. | Drive GPIO4_B7 high at boot (gpio-hog or a reset line of the device that needs it). |
| USB | USB_OTG0 on the CM4 USB pins, VBUS detect tied high. | `usb_host0_xhci` / OTG as on the SOQuartz; `dr_mode = "otg"` or `"host"` depending on the carrier. |

The GPIO assignment of all 28 CM4 GPIO pins is identical to the SOQuartz, so the 40-pin header, I2C, SPI, PWM and
LED pin definitions of the SOQuartz device tree apply unchanged. `cm4-pinmap.csv` lists every pin.

### DDR loader

- **Use the 1056 MHz LPDDR4X loader** (`rk3566_ddr_1056MHz_*.bin` from rkbin; take the newest version). At 2112 MT/s
  the full LPDDR4X bus passes the signal simulation of the routed board at the worst corner (weak drive, heavy load,
  default drive 40 ohm / ODT 60 ohm): DQ and DMI read and write +82 mV, DQS +381 mV, CA +63 mV, CS/CKE +65 mV, CK
  +343 mV against the JEDEC receive mask.
- **3120 MT/s (the RK3566 maximum, 1560 MHz loader) is not recommended.** With the default ODT 60 ohm the data lines
  fail the receive mask by about 20 mV (worst nets DDR_DMI1_a and DDR_DQ8_a). With drive 40 ohm and ODT 40 ohm they
  pass by +18 mV. Only try 3120 MT/s with those settings (set in the loader with rkbin's `ddrbin_tool`) and a memory
  stress test.

### HDMI

- Up to 1080p60 (1.485 Gb/s per lane) has no special requirement.
- HDMI 1.4 at 3.4 Gb/s (4K30) passes the simulation only with the HDMI transmitter's source termination enabled; without
  it the simulation fails by 48 mV. Enable it in the HDMI PHY configuration before using 4K30.
- HDMI 2.0 at 5.94 Gb/s passes against the TP2 receiver-equalised mask.

## Simulated interfaces (routed board, worst corner)

| Interface | Result |
|---|---|
| LPDDR4X 2112 MT/s, all 32 DQ, 4 DMI, 4 DQS, CA, CS/CKE, CK | pass (min +63 mV) |
| LPDDR4X 3120 MT/s, default ODT 60 ohm | data lines fail by about 20 mV; pass with ODT 40 ohm (+18 mV) |
| HDMI 2.0 5.94 Gb/s | pass |
| HDMI 1.4 3.4 Gb/s | pass with TX source termination, fail without |
| MIPI DSI / CSI 1.5 Gb/s | pass |
| PCIe 2.0 5 GT/s, REFCLK | pass. PCIe pairs are about 100-109 ohm against Rockchip's 85 ohm guidance; the simulation uses the real impedance. |
| USB 2.0 480 Mb/s | pass |
| eMMC HS400, SD SDR104 | pass |

## Not yet tested on hardware

This is the first prototype. The simulations and design checks pass, but DDR training, power sequencing and the
physical USB, HDMI, PCIe and display links have not been tested on a real board. A first-boot problem is most likely a
loader or device-tree setting, not a wiring fault. Watch the debug console first.
