"""Collect exact-candidate results; refuse a summary if cases are missing/failed."""
from pathlib import Path
import json,shutil,hashlib,re
E=Path(__file__).resolve().parent;C=E/'si-fix-d';O=C/'simulations';S=Path('/workspace/rk3566-clearance-sim');V=S/'research/hdmi-eco/validation'
for n in ['ddr-all-nets.json','hdmi-frequency-results.json','operating-clock-results.json','topology-checks.json']:shutil.copy2(V/n,O/n)
for n in ['rules.json','dphy.json']:shutil.copy2(S/'source/si/out'/n,O/n)
shutil.copy2(S/'source/route/ddr_timing.json',O/'ddr-timing.json');shutil.copy2(S/'research/hdmi-eco/si/ddr-board-precision.json',O/'experimental-ddr-ordered.json')
d=json.load(open(O/'ddr-all-nets.json'));h=json.load(open(O/'hdmi-frequency-results.json'));cl=json.load(open(O/'operating-clock-results.json'));ev=json.load(open(C/'evaluation.json'))['summary'];drill=json.load(open(C/'drill-spacing.json'))
assert len(d['results'])==146 and not d['errors'];assert all(x['finite_waveform'] and x['complete_transient'] and x['model_eye_open'] for x in d['results'])
assert len(h['results'])==48 and not h['errors'];assert all(x['finite'] and x['eye_height_mV']>0 and x['positive_eye_width_ps']>0 for x in h['results'])
assert len(cl['results'])==9 and all(x['finite'] and x['eye_height_mV']>0 for x in cl['results'])
assert all(ev[k]==0 for k in ['affected_vias','applicable_comparisons','copper_spacing_faults','edge_faults','hole_spacing_faults','pad_spacing_faults','reference_trace_conflicts']);assert not ev['open_nets'] and not ev['pair_skew_faults'];assert all(not v for v in drill.values())
for n in ['ddr-timing.log','dphy.log','pair-delay-candidate-reference.log']:assert 'RESULT: PASS' in (O/n).read_text(),n
pairlog=(O/'native-pair-sim.log').read_text();assert '17 pairs; worst P/N crossing skew' in pairlog
rules=json.load(open(O/'rules.json'));assert all(v['level']!='FAIL' for v in rules.values());assert '0 supply nets fail' in rules['R4_power_dc']['summary']
summary=dict(candidate='si-fix-d',scope='LOCAL experiment only; no publication or order authorization',connected_nets=237,geometry=ev,drill=drill,static_pair_checks=17,ddr_cases=146,ddr_min_eye_mV=min(x['eye_height_mV'] for x in d['results']),hdmi_cases=48,hdmi_experimental_cases=40,hdmi_min_experimental_eye_mV=min(x['eye_height_mV'] for x in h['results'] if x['case']=='updated'),periodic_clock_cases=9,periodic_clock_min_eye_mV=min(x['eye_height_mV'] for x in cl['results']),rule_levels={k:v['level'] for k,v in rules.items()},limitations=['Generic I/O and assumed stackup, no verified device/connector models or coupled field extraction','HDMI extreme 6 Gb/s clock PRBS eye only about 7.1 mV, not robust margin; not the negotiated clock waveform','Coupling, reference, power and crosstalk warnings remain','Original DDR geometry-identity guard fails as expected after explicitly authorized changes; original log and reference retained, candidate identity is not electrical proof','Independent PCIe topology model reports approximately 4.52 ps crossing skew despite static mask pass; model metrics are distinct','No hardware boot/display qualification or ordering signoff'])
render=json.load(open(C/'rendered-checked/evaluation.json'))['summary']
assert not render['open_nets'] and not render['pair_skew_faults']
assert all(render[k]==0 for k in ['affected_vias','applicable_comparisons','copper_spacing_faults','edge_faults','hole_spacing_faults','pad_spacing_faults','reference_trace_conflicts'])
assert all(not v for v in json.load(open(C/'rendered-checked/drill-spacing.json')).values())
summary['rendered_geometry_checks']='PASS';summary['fabrication_file_count']=15
(C/'results-summary.json').write_text(json.dumps(summary,indent=2)+'\n')
files={str(p.relative_to(E)):hashlib.sha256(p.read_bytes()).hexdigest() for root in [C] for p in root.rglob('*') if p.is_file() and p.name!='evidence-hashes.json'}
for n in ['REPORT.md','saved-board-preservation.log','evaluate.py','drill_count.py','prepare_simulation.py','fix_skew_local.py','fix_pcie_local.py','fix_hdmi_clock_local.py','tune_pairs_experiment.py','global_nudge.py','make_local_board.py','verify_rendered.py','finalize_evidence.py']:files[n]=hashlib.sha256((E/n).read_bytes()).hexdigest()
(C/'evidence-hashes.json').write_text(json.dumps(files,indent=2)+'\n');print(json.dumps(summary,indent=2))
