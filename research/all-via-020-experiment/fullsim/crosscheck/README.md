# Cross-checks of the signal-integrity simulation

Each script runs on the locked v0.1.47 board (`locks/g5v0147.json`). It writes its output to `results/` here. Run them from anywhere:

```bash
pip install -r ../../../hdmi-eco/requirements-validation.txt
python3 ../lock.py check g5v0147
python3 ngspice_worst_cases.py
python3 openems_line_values.py
python3 field_solver_vs_openems.py
python3 ram_fine_sweep.py
```

`ngspice_worst_cases.py` needs `ngspice` on PATH (`apt-get install ngspice`).

| Script | What it checks | Result (committed in `results/`) |
|---|---|---|
| `ngspice_worst_cases.py` | Re-solves the worst link of every interface (all 3 corners, 22 cases) in ngspice, instead of the built-in frequency-domain solver. | Same pass/fail on all 22. RAM DQ 17.7 → 9.0 mV, HDMI 1.4 (termination on) 46.3 → 11.3 mV, HDMI 2.0 57 → 84 mV, eMMC CMD 161 → 183 mV. |
| `field_solver_vs_openems.py` | Compares the 2D field solver against OpenEMS 3D coupons (`hdmi-eco/si/openems-{ms,sl}.s2p`). | Microstrip: 76.7 Ω / 5.685 ps/mm vs 68.8 Ω / 6.118. Stripline: 61.4 / 6.836 vs 59.3 / 7.231. |
| `openems_line_values.py` | Reruns the 22 worst cases with line impedance and delay scaled to the OpenEMS values. | Same pass/fail on all 22. Largest change 27 mV (eMMC CMD). RAM DQ 17.7 → 22.0 mV. |
| `ram_fine_sweep.py` | Fine RAM speed sweep from 2,666 to 3,120 MT/s on 36 lines × 2 directions × 3 corners, at ODT 60 and ODT 40. | Worst margin at ODT 60: 2,800 MT/s 42.0 mV, 3,000 MT/s 20.3 mV, 3,120 MT/s 17.7 mV. |

The worst margin stays at or above 40 mV up to 2,800 MT/s. That is the highest RAM speed we call reliable.
