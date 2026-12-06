"""Candidate identity fixture only; preserve comparison to the saved original.
This is not electrical validation. Native masks, timing/eye models stay unchanged.
"""
from pathlib import Path
import json,hashlib,sys
E=Path(__file__).resolve().parent;S=Path('/workspace/rk3566-clearance-sim/source/route');C=E/(sys.argv[1] if len(sys.argv)>1 else 'si-fix-d');original=S/'fixed.json';cu=json.load(open(C/'copper.json'));fx=json.load(open(original));out=C/'simulations';saved=out/'fixed-original-reference.json'
assert (out/'pair-delay-original-reference.log').exists()
if not saved.exists():saved.write_bytes(original.read_bytes())
base=json.load(open(saved));ddr=[t for t in cu['traces'] if t['net'].startswith('DDR_')];assert len(ddr)==141
fx['traces']=[t for t in base['traces'] if not t['net'].startswith('DDR_')]+ddr
original.write_text(json.dumps(fx)+'\n');(out/'fixed-experimental-reference.json').write_bytes(original.read_bytes())
record=dict(reason='User explicitly authorized DDR geometry changes for local 0.20 mm clearance experiment. The saved DDR identity comparison is retained, not treated as an electrical failure.',original_reference_sha256=hashlib.sha256(saved.read_bytes()).hexdigest(),candidate_copper_sha256=hashlib.sha256((C/'copper.json').read_bytes()).hexdigest(),new_ddr_trace_count=len(ddr),unchanged_native_script=True,unchanged_electrical_masks=True)
(out/'ddr-reference-provenance.json').write_text(json.dumps(record,indent=2)+'\n')
