# Data scripts for the simulation demo site

These scripts build the JSON files the demo page loads. Output goes to `out/` here, or to `$SITE_OUT` if set. Run them in this order:

```bash
python3 screen.py                 # every link at every corner + RAM speed sweep -> screen.json, sweep.json
python3 capture.py                # eye waveforms for the page -> eyes.json
python3 capture_rates.py          # eyes at each RAM speed (incl. 2800) -> rates.json
python3 capture_tune.py           # HDMI termination / drive variants -> tune.json
python3 capture_corners.py        # eyes at each corner -> corners.json
python3 build_data.py             # summary tables -> data.json
python3 board.py <circuit.json>   # board viewer geometry -> board.json
```

`board.py` takes the published `dist/index/circuit.json` of `abse/rk3566-lpddr4-module` v0.1.47.

The short notes in `data.json` were hand-edited for the page after `build_data.py` ran. Two HDMI notes were reworded so they don't overclaim. Regenerating gives the same numbers but the original note wording.
