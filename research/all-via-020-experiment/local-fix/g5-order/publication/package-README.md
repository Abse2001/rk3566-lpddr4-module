# RK3566 LPDDR4X compute module, v0.1.35

6-layer, 1.2 mm (JLC06121H-1080A), ENIG, via-in-pad filled and capped. CM4-compatible connectors.
This release is the fixed 0.20 mm via-clearance board: full DRC on the rendered board has 0 faults with JLC's 0.20 mm
via-hole-to-copper rule, and the signal-integrity screen passes (LPDDR4X 3120 MT/s, HDMI 1.4/2.0, MIPI, PCIe, USB, eMMC, SD).

Order files: Gerbers from this page's fabrication download or `gerbers-g5.zip` on GitHub (path below), `fab/bom.csv`, `fab/cpl.csv` (rotations verified against JLC footprints, 236/236).
Status: ready for a small prototype order. Open points (PCIe 100 ohm vs 85 ohm guidance, LDO U7 temperature, CM4
connector fit, generic chip models) are listed in GitHub: Abse2001/rk3566-lpddr4-module, branch
experiment/all-via-clearance-020, research/all-via-020-experiment/local-fix/g5-order/ORDER-READINESS.md.
