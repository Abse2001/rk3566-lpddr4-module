# Continued full-spec validation — local work in progress

The current local geometry/screening candidate is `factory-polished-final/copper.json` plus `planes.json`: 20 strict outer-pad via clearances remain. `reference-layer-cleared` is still the most recent fabrication-export/readback checkpoint; its archive does not contain these newer trace changes. The previously delivered `si-fix-d` archive and public/saved board remain unchanged. No new ordering approval is implied.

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

## Corrected 1.2 mm return-reference audit and checked fabrication checkpoint

The old R1 audit retained the 1.6 mm stackup's choice of inner2 as the primary reference. At the selected 1.2 mm Z coordinates, inner4 GND is 0.115 mm from inner3; inner2 is 0.748 mm away. Correcting that choice, without changing the original rise-length mask, exposed five over-limit uncovered slots in the prior candidate. Regenerating ground from the current copper removed obsolete holes, but did not clear those five slots.

Five slow trace pieces (four VCC3V3_PMU pieces forming one tree, and one GPIO14 piece) were moved from inner4 to inner2. Their XY coordinates and widths are unchanged; no vias were added. Every DDR and high-speed trace geometry remains identical to `ddr-checked`. The planes were rebuilt and power islands re-cut around current copper. The resulting `reference-layer-cleared` has zero manufacturer-category clearance/basic DRC faults, all 237 nets connected, zero physical drill-spacing faults, all 17 static pair masks passing and zero corrected primary-reference hard failures. Five reference warnings remain. This is geometric screening, not EM compliance.

All 146 DDR, 48 HDMI, nine operating-clock, 17 native pair and D-PHY simulations were rerun; eight material/channel sensitivity cases pass. The five VDDQ conditional DC loads were rerun too. Native R2/R3/R4/R5 warnings are retained. Models remain generic and the material envelope remains assumed.

The separate `/workspace/rk3566-reference-fixed-board` package was rendered and exported successfully to 15 fabrication files. A Node stack-size flag resolved exporter recursion on large pours without changing/simplifying geometry. Rendered readback passes correspondence and independent manufacturer-category DRC/connectivity. The local `rk3566-reference-fixed-local-experiment.zip` contains only board/build/fabrication inputs and outputs; simulation/solver files stay outside it. See `reference-layer-cleared/package-manifest.json` for hashes. It is not order approval.

## Strict blanket clearance experiments and PCIe impedance screening

The best strict branch before the latest polish is `ground-contact-checked`: 40 affected vias / 69 comparisons, two basic copper faults, two CSI skew failures, all nets connected. It is NOT accepted. Two connector escape transitions needed explicit off-pad connections; one GND via was relocated with short local routes. Those changes require renewed return-path qualification. A discovered LP diagonal via-pad contact approximation was replaced with conservative rounded-rectangle halfplanes; two regression tests pass. The latest eight small discrete moves are being evaluated separately and cannot replace the passing candidate without the full gates.

Rockchip's RK3566 Hardware Design Guide V1.1 table 2-37 specifies PCIe TX/RX 85 ohm differential +/-10%, refclk 100 ohm +/-10%. Finite-copper 2D cross-section screening found the mostly uncoupled 0.10 mm pre-cap sections may be too high in impedance. A separate 0.17 mm width trial passes geometric rules, but is not accepted into the fabricated checkpoint. Nominal uncoupled outer/inner single-ended estimates are 41.69/42.92 ohm; widths 0.15–0.19 mm give 39.18–45.63 ohm across these layers. This width sweep is an assumption, not a guaranteed etch/material range. Close coupled pairs must not blindly receive the same width.

The cross-section solver passed mesh refinement and homogeneous-dielectric consistency checks and agrees within 2.2–3.1% with the repository's older zero-thickness openEMS reference geometries. Actual fabrication impedance, 3D transitions and device compliance remain unverified. A full-module generic PCIe topology model now includes both sides of the existing 100 nF 0201 AC caps. Both candidates have positive synthetic eyes at nominal/high assumed loading; widening reduces modeled crossing skew but also reduces eye height, so no blanket improvement is claimed. New optional network model parameters preserve existing HDMI responses exactly at eight comparison points.

The eight-move `strict-polish-checked` trial finished with 39 affected vias but 90 comparisons (worse than 69), two copper faults and the same two CSI skew failures; connectivity remains intact. It was rejected as an overall improvement. The best strict branch remains `ground-contact-checked`.

## New strict-clearance checkpoint: 26 vias, with CSI and HDMI regression repaired

`clock-common-3ps-checked` is the current strict work-in-progress branch. It has **26 affected vias / 55 strict comparisons**, zero basic copper/edge/pad/reference-trace faults, all 237 nets connected, zero physical drill-spacing faults/duplicates, and all static P/N masks passing. This is not a strict-clearance PASS and has not replaced the saved/public board or the manufactured-output checkpoint.

The original repository matching solver restored CSI D2/D3 static matching to near zero. A subsequent D2N-only local shove removed the two basic copper-spacing faults. Restoring 18 tiny PMIC via offsets to their narrow-pad centerlines cleared 14 strict violations; the largest movement was 0.0005062 mm. No drill sizes, pads, clearances or original 0.0001 mm numerical acceptance tolerance were changed. These near-exact-pitch locations have negligible nominal clearance margin and are not a fabrication-tolerance guarantee.

After the five slow layer moves and fresh planes were incorporated, `strict-reference-checked` passed all geometric gates except the 26 strict via clearances. Its full rerun passed 146 DDR cases (finite/complete/open), eight material/channel cases, D-PHY, 17 native pairs and nine operating clocks. But the 6 Gb/s high-loading PRBS clock stress case regressed to -4.189 mV / zero positive width. That regression is retained in its evidence; it was not waived on account of being an over-rate clock stress.

Restoring the old entire HDMI clock geometry reopened that eye, but reintroduced two more strict via violations; restoring only traces failed stress and static matching. Those trials are not accepted. Two attempts to eliminate the clock-N two-via detour found no frozen-foreign-copper local path and were also rejected.

Using the unchanged repository group-matching tuner, both clock members then received the same 3 ps local addition, followed by normal P/N matching. `clock-common-3ps-checked` passes all 48 rerun HDMI cases with minimum 49.489 mV eye height and 72.917 ps positive width, and rerun native 17-pair/clock/rule checks. DDR and MIPI copper are exactly identical to the immediately preceding fully rerun branch; `simulations/unchanged-input-evidence.json` records object counts and hashes rather than claiming new DDR/D-PHY runs. These uncoupled generic models still omit real devices, mutual fields, dynamic PDN and qualified manufacturing tolerances. Primary return-reference checking has no hard failures; warnings remain.

Direct small jumps, one-via local A* escapes, and a three-via I2C escape failed to find acceptable paths in several fixed-pad pockets. A larger SCL seed/shove reduced two via counts but added two copper faults, so it was rejected. An elastic LP diagnostic identifies blocking hard inequalities only; it never writes relaxed geometry or contributes PASS evidence. Spatial-indexed pad-contact lookup retains the same contact/frozen-node counts and speeds further searches. All solver changes remain repository research files, outside board-only packages.

Further work must clear the remaining 26 strict via positions and retain the repaired SI screens. Diagnostics identify opposing top BGA pads and bottom decoupling lands around the two SD-clock vias: a continuous local nudge with those fixed pads is infeasible. Any passive placement experiment must update the actual rendered component lands and build inputs, then rerun full pad/connectivity/clearance checks; moving only an abstract obstacle is not a board fix.

Of the remaining 26 strict vias, **8 vias / 20 comparisons also violate the original manufacturer-category hole-to-trace/inner-copper scope**. Thus this branch is not a manufacturer-clearance pass either. Zero basic copper DRC is a separate condition and must not be read as zero hole-to-copper violations. The preserved `reference-layer-cleared` fabrication checkpoint remains the manufacturer-category passing one. The five conditional VDDQ DC loads pass on the new branch; all 38 original board/build dependency hashes still match.

## Current checkpoint: factory-polished-final — 20 strict vias remain

The new independent result is **20 affected vias / 29 comparisons**, all against outer component lands. Manufacturer-category hole-to-track/inner-copper violations are now zero. Basic copper/edge/pad/reference-trace faults are zero, all 237 nets are connected, physical drill-spacing faults and duplicate logical holes are zero, and all static pair masks pass. Full strict clearance still FAILS; this is not order approval.

An elastic diagnostic located the obstruction behind failed hard-factory shoves: long DDR DQS sections could not move locally without displacing the entire long segment toward another trace. `subdivide_factory_neighbors.py` inserted collinear control points, checking unchanged physical seed geometry, then the original LP engine made local bends. Hard factory-hole constraints remained enforced. Refinement from 0.02 mm through 0.005/0.003 to 0.0005 mm removed nonlinear spacing residuals. Tiny PMIC pad-center offsets were restored again. Failed/coarse candidates remain separate. No pads, components, widths, drill sizes or acceptance limits were changed.

The final ground planes were regenerated and independently checked. The HDMI copper was restored exactly to the passing common3ps checkpoint, preventing submicron canonical-node snapping from changing the frozen geometry. All HDMI/USB object identities are recorded. Seventeen DDR trace objects (including inserted control points) and one DDR via differ from the preceding 26-via checkpoint; affected MIPI/PCIe objects also changed locally. The final actual candidate was adapted back into all 141 ordered DDR wire chunks and screened afresh.

Fresh results: all **146 DDR** cases finite/complete/open, all **eight** assumed-material/channel cases PASS, **17 native pairs** with worst modeled crossing skew 5.75 ps, **D-PHY PASS**, no hard native interface/power failures, and all five conditional VDDQ DC loads above the declared static floor. Native coupling, timing, reference, power and crosstalk warnings remain. The 48 HDMI cases (minimum 49.489 mV) and nine operating clocks refer to exactly identical HDMI inputs at `clock-common-3ps-checked`; no new HDMI run is claimed. This reuse is limited to the uncoupled generic model, not physical-field equivalence of the whole board.

The original DDR identity comparison was rerun and its expected mismatch retained. A separate candidate identity fixture locks the 141 authorized new trace objects and passes the unchanged native pair-delay checker. This is bookkeeping, not a substitute for the independent timing/material/eye runs.

`factory-polished-final/remaining-clearances.csv` lists all 20 remaining positions with stable original via IDs. PMIC_SLEEP near the crystal is worst at about 0.150 mm; the others include SCL0, oscillator, LDO/feedback, eMMC, GPIO, SD and supply escapes. Several are blocked by opposing top BGA and bottom passive lands. The next work is local escape or rigid small-passive placement experimentation with real pad/build propagation, not abstract obstacle movement. PCIe impedance work and accurate vendor/fabricator models remain unresolved. The exported archive is still the older separately preserved reference-layer-cleared board; no newer build has been published or ordered.


## Local progress: 10 strict vias remain, full readback checkpoint at 12

The latest `sd-supply-neck-checked` native result has **10 affected vias / 15 comparisons**, zero basic copper/edge/pad/reference-trace faults, no open nets and no static pair failures. This is still a strict-clearance failure and has not had full fabrication readback or simulation. The saved/public board remains unchanged.

`bga-passive-balanced-final` is the latest fully built and actual-copper/pad/plane-readback checkpoint: 12 strict vias remain, all 1695 pad coordinates agree exactly, 15 fabrication outputs were generated and full generic screening was rerun (146 DDR, 48 HDMI, 9 operating clocks, D-PHY and 8 material/channel scenarios). The 65 courtyard warnings remain recorded. Generic simulations do not establish real-device or fabrication-tolerance compliance.

Eight capacitors moved rigidly with their actual placement data. Precise rendered pad coordinates replaced rounded research pad coordinates; the newly exposed 0.4 micrometre local ground defect was fixed. No pad dimensions, drill sizes or DRC thresholds changed. A PMIC_SLEEP middle connection moved to inner2 using existing transitions, removing the trapped via (11 remaining). The latest SD supply fix centers one via and shifts two adjacent power neck boundaries by 6 micrometres (10 remaining).

To accelerate further work, independent candidate fixes are screened in batches before rendering and full simulation. Failed boot-region shoves and direct VDDA junction moves are retained as rejected experiments; none replaced the accepted candidate.


## Latest local checkpoint: 9 strict vias remain

`ldo-redundant-final` removes redundant VCC_1V8 transition orig1273 and the 21 micrometre narrow top stub orig1457. The existing inner3 rail and 0.3 mm top connection through via1274 remain unchanged. Ground planes were regenerated. Independent native checks report **9 affected vias / 13 comparisons**, no basic copper/edge/pad/reference-trace faults, no open nets and no static pair failures.

Fresh native rules report zero hard failures. The VCC_1V8 declared-load screen retains 66.4 mV maximum drop and 0.7 A maximum via current; existing warnings remain (11 power nets WARN). This is not dynamic PDN or actual-device qualification. Full fabrication readback and all fresh eye simulations remain at the preserved 12-via checkpoint. The rejected SD-data shove has 11 affected vias and was not adopted. Boot-cluster shoves were infeasible or transferred violations and were rejected. The broad direct-move batch found no clean direct jumps for the remaining vias.

All 38 original board/build hashes still match. A board-only ZIP of the fully built 12-via checkpoint is preserved locally, including fabrication outputs and excluding solver/test code. Nothing was pushed, published or ordered.


## Accepted geometry/power checkpoint corrected: pmic-redundant-checked

A separate same-net drill audit found that the SD power adjustment in the initial 10- and 9-via stages put orig1247/1248 only 0.194499 mm apart at the drill edges. Those earlier stages are **not all-clearance passes**. Moving via1247 left by 6.5 micrometres repaired drill spacing but created foreign-pad/track holes and was rejected.

The replacement `pmic-redundant-checked` removes redundant via1247 and duplicate narrow top stubs1410/1413, keeping the existing 0.3 mm inner3 and top connections through via1248. It passes physical drill spacing (zero faults/duplicates), basic/native connectivity/static gates, and fresh native power/reference rules (zero hard failures, existing warnings remain). All 237 nets are connected. **9 strict outer-land vias / 13 comparisons remain**. The existing declared-load VCC_1V8 DC estimates remain 66.4 mV maximum drop and 0.7 A maximum via current. This supersedes the initial 9-via stage and its rejected 6.5 micrometre repair.

Full fabrication readback and all fresh eye screens still refer to `bga-passive-balanced-final` (12 remaining). The newer local result is not fabrication approval and has not been pushed.
