# Added components

Public JLC price/stock snapshots checked on 2026-12-05. These are the lowest qualified unit-cost choices among the parts examined; prices and stock can change.

| References | Manufacturer / part | JLC/LCSC | Qty | Unit USD | Stock snapshot |
|---|---|---|---:|---:|---:|
| D1–D8 | ElecSuper ESD5311N-2/TR-ES | C41409262 | 8 | 0.0174 | 15,367 |
| U8 | TI TPD4E05U06DQAR | C138714 | 1 | 0.0869 | 32,751 |
| Q2 | JSCJ 2SK3018 | C194460 | 1 | 0.0267 | 160,503 |

Added component cost: **$0.2528/module**, excluding assembly, extended-part setup fees and shipping. These three new part types are extended parts; setup fees can dominate small prototype orders. D1–D8 stock supports approximately 1,920 modules at eight diodes each before any other demand.

D1–D8 protect the eight TMDS conductors, with specified maximum 0.32 pF capacitance. Their bidirectional two-pin construction makes electrical polarity symmetric. U8 protects connector-side DDC, HPD and CEC with 5.5 V working voltage. Q2 isolates CEC, with gate at 5 V, source on SoC CEC and drain on connector CEC. The existing SoC-side CEC pull-up and DDC level shifter remain. Q2 pins are 1 gate, 2 source, 3 drain.

The selected manufacturer datasheets and public JLC/EasyEDA evidence are retained here. Footprint dimensions were derived from the corresponding supplier packages. Component selection and geometric checks do not establish HDMI compliance or a production ESD rating; see [SI-REVIEW.md](SI-REVIEW.md).
