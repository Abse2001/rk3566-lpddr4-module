"""Run the original independent DDR checker without changing its masks.

Adapt only its historical absolute import and Bun JSON I/O, and capture the
full DRC issues. Unlike the legacy script, return failure when its RESULT fails.
This report must remain separate from the native full-board DRC result.
"""
from pathlib import Path
import hashlib, json, os, subprocess, sys

G = Path(__file__).resolve().parent
R = G.parents[2]
C = G / sys.argv[1]
S = Path(os.environ.get('SIM_WORKSPACE', '/workspace/rk3566-clearance-sim'))
D = C / 'simulations'
D.mkdir(exist_ok=True)
original = R / 'source/route/rk-check.ts'
source = original.read_text()
library = Path(os.environ.get('FANOUT_SOLVER_INDEX',
    '/workspace/core/node_modules/@tscircuit/fanout-solver/lib/index.ts'))
tsx = os.environ.get('TSX_BIN', '/workspace/core/node_modules/.bin/tsx')
issue_file = D / 'rk-check-drc-issues.json'
adapted = source.replace('"/home/user/ts/fanout-solver/lib/index.ts"',
                         json.dumps(str(library)))
assert adapted != source, 'Historical import changed; inspect before adapting'
lines = adapted.splitlines()
position = next(i for i, line in enumerate(lines) if line.startswith('const drc:'))
lines.insert(position + 1,
    f'await writeFile({json.dumps(str(issue_file))}, JSON.stringify(drc, null, 2))')
adapted = ('import { readFile, writeFile } from "node:fs/promises"\n'
    'const Bun = { file: (path: string) => ({ json: async () => '
    'JSON.parse(await readFile(path, "utf8")) }) }\n' + '\n'.join(lines) + '\n')
script = S / 'source/route/rk-check-adapted.mts'
script.write_text(adapted)
command = [tsx, str(script), str(S / 'research/hdmi-eco/si/ddr-board-precision.json'),
           str(S / 'source/route/ddr.input.json')]
with (D / 'rk-check.log').open('w') as f:
    result = subprocess.run(command, stdout=f, stderr=subprocess.STDOUT)
log = (D / 'rk-check.log').read_text()
passed = result.returncode == 0 and 'RESULT: PASS' in log and 'FAIL  ' not in log
package = json.load(open(library.parents[1] / 'package.json'))
record = dict(classification='Original repository DDR checker; not a waiver of failures',
    source_sha256=hashlib.sha256(source.encode()).hexdigest(),
    adapted_sha256=hashlib.sha256(adapted.encode()).hexdigest(),
    adapter_changes=['absolute import path', 'Bun.file JSON loader', 'DRC issue capture'],
    thresholds_and_validation_logic_unchanged=True,
    validator_package=package['name'] + '@' + package['version'], command=command,
    process_exit_code=result.returncode, checker_result='PASS' if passed else 'FAIL')
(D / 'rk-check-adapter.json').write_text(json.dumps(record, indent=2) + '\n')
print(record['checker_result'], 'see', D / 'rk-check.log')
sys.exit(0 if passed else 1)
