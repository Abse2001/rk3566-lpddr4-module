# Continued full-spec validation — local work in progress

The current improved candidate is `ddr-checked/copper.json` plus `planes.json`. It supersedes `checked/` for DDR timing. The previously delivered `si-fix-d` archive and public/saved board remain unchanged. No new ordering approval is implied.

## Completed improvements

- The HDMI D1 and DSI D2 pairs previously passed with only about 0.002–0.003 ps nominal margin. Local trace compensation now puts both near zero static skew, with the original masks unchanged. Independent DRC and all-net connectivity remain clean.
- Channel-A DDR clock legs each received the same 3 ps local delay addition. Native nominal CA-to-clock mismatch improved from 70.77 to 67.77 ps. The earlier assumed inner-Er=4.6 sensitivity case now passes at 71.83 ps against 74.49 ps. All eight original inner-Er/channel combinations pass. This assumed envelope is not a manufacturer-guaranteed material range.
- All 146 generic DDR PRBS cases were rerun on the modified DDR geometry and have finite, complete, open eyes. The 48 HDMI cases and D-PHY pass on the improved HDMI/DSI geometry; the subsequent DDR-only clock edit leaves their trace geometry unchanged. `simulation-provenance.json` records that comparison. Native 17-pair ngspice and interface/power rules were also rerun.
- Independent applicable 0.20 mm clearances, basic DRC, physical drill spacing and connectivity remain passing on `ddr-checked`.

## Actual parts and voltage verification

The actual populated memory is **Samsung K4U6E3S4AA-MGCL, C2920249**, as confirmed in `roles.json` and rendered U2 manufacturer/supplier fields. The Hynix-named imported module supplies its footprint; it does not define the populated MPN. Samsung's original datasheet confirms 1.8 V / 1.1 V / 0.6 V supplies and LPDDR4X operation. Therefore the investigated LPDDR4-versus-LPDDR4X voltage concern is **not a confirmed fault** on this board. No memory or rail substitution was made.

The retrieved JLC data reports 265 units of C2920249 and 4,950 units of the actual **XYECONN XY-100DP-DF40C, C53200820** header. Stock is a dated observation and was not reserved. The board does not populate the genuine Hirose header whose model supplied the mechanical comparison; its electrical model cannot automatically qualify the XYECONN part.

Sources:

- [Selected Samsung part at JLCPCB](https://jlcpcb.com/partdetail/Samsung-K4U6E3S4AAMGCL/C2920249)
- [Samsung original datasheet mirrored by LCSC](https://atta.szlcsc.com/upload/public/pdf/source/20240929/7BB50846226B2390715312BE2DCC442F.pdf)
- [TI TLV758P datasheet](https://www.ti.com/lit/ds/symlink/tlv758p.pdf)
- [Hirose original connector page, for comparison only](https://www.hirose.com/en/product/p/CL0684-4032-1-51)

Downloaded documents are research inputs outside the board package. No verified Rockchip/Samsung IBIS/package models or actual XYECONN mating-connector S-parameters were obtained in the public-source searches. A similar vendor's model would remain a proxy.

## Additional VDDQ power coverage

The original `currents.json` omits **VCC0V6_DDR** entirely. Its native power pass therefore did not validate that rail. `vddq_coverage.py` now reuses the unchanged native resistor-network solver for explicit 0.185–0.500 A load scenarios, including a declared U1/U2 current split.

The declared 1.8k/20k divider gives nominal 0.5995 V. With assumed 1% resistors and TI's 1% accuracy, the low-source estimate is about 0.5925 V. Estimated worst-pin voltage remains above Samsung's 0.57 V static minimum in all five load scenarios (about 0.5869 V at 0.5 A). This is conditional DC screening; controller current and dynamic droop are not vendor-verified.

TI rates the SOT-23 TLV758P for up to 500 mA and junction temperature up to 125°C. Its published JEDEC junction-to-ambient resistance is 176.9°C/W. The resulting illustrative thermal estimates exceed 125°C at 85°C ambient once load exceeds roughly 188 mA. This is **not a measured board thermal failure**: actual board copper, cooling, ambient, controller consumption and duty cycle are unverified. It prevents claiming a full-temperature regulator qualification from the DC pass. Do not silently change the LDO on that assumption alone.

## Remaining work / signoff limits

1. Test the stricter blanket 0.20 mm rule against outer-layer pads too, separately from the documented manufacturer categories. The first 0.04 mm LP shove was infeasible; a larger-step attempt is being evaluated. Preserve the passing candidate and inspect exact obstruction geometry before any local reroute or pad/via modification.
2. Verify rendered/fabrication outputs again after a final candidate is selected. The old archive represents si-fix-d, not these new trace changes.
3. Continue reviewing native coupling, reference, crosstalk and power warnings. They are not all hard-limit failures, and an arbitrary warning threshold is not a substitute for device compliance.
4. Actual stackup tolerances, chip/package/PVT models, actual connector/ESD/cable models, coupled extraction, dynamic PDN/startup, thermal envelope and firmware/prototype testing remain unverified. They must not be marked PASS merely because generic eyes are open.

The goal remains active. No model limits have been relaxed, no tests were suppressed, and no experiment was published.

### Stricter clearance experiments (not accepted)

The stricter independent baseline finds **202 vias / 254 comparisons** below 0.20 mm when outer pads and all copper categories are included. This is broader than the previous manufacturer-category count of zero.

A diagnostic coordinated shove reduced this to 47 vias / 81 comparisons, but introduced four basic spacing faults and three pair-skew failures. A fine-step refinement reached 45 vias / 86 comparisons, two basic faults and the same three skew failures. These outputs are not passing candidates and their simulations are not signoff evidence.

Two eMMC vias were trapped between four unused BGA lands: at 0.5 mm pitch, a central 0.15 mm hole has only about 0.159 mm hole-to-land clearance. A continuous nudge cannot meet the blanket 0.20 mm rule within that pocket. `escape_emmc_vias.py` moves their layer transitions outside the NC-pad field while retaining the fixed lands and attached trace ends. After coordinated shoving, this experiment has 46 vias / 82 comparisons left, four basic faults and three skew failures. Its total clearance deficit decreased, but it is still not acceptable.

The LP's soft hole targets are optimization/diagnostic slack, not relaxed acceptance rules. Independent strict DRC remains the hard acceptance gate. No strict experiment has replaced `ddr-checked` or the archived si-fix-d board. Next work: identify other trapped via placements, test discrete moves to legal source-pad/escape positions, locally reroute only the affected segments when necessary, then restore pair timing and rerun the complete geometry/electrical checks.

JLC's current impedance-calculator guide still explicitly bases 4–8-layer calculations on NP-155F. The selected TG135 description alone does not establish that construction: [official calculator guide](https://jlcpcb.com/help/article/user-guide-to-the-jlcpcb-impedance-calculator). No fabrication material was silently changed.
