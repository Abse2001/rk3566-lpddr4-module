"""Export only the board's transitive imports and build/fabrication entry points."""
from pathlib import Path
import re,shutil,json,sys,subprocess,hashlib
R=Path(__file__).resolve().parents[1]
OUT=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else R/'dist/circuit-source'
seen=set()
def collect(p):
    p=p.resolve()
    if p in seen:return
    seen.add(p)
    if p.suffix not in {'.ts','.tsx','.mts'}:return
    for m in re.finditer(r'''(?:from\s*|import\s*)["'](\.[^"']+)["']''',p.read_text()):
        q=p.parent/m[1]
        found=next((a for a in [q,q.with_suffix('.tsx'),q.with_suffix('.ts'),q/'index.ts'] if a.is_file()),None)
        if found is None:raise RuntimeError((p,m[1]))
        collect(found)
collect(R/'index.tsx')
for n in ['build.mts','export-gerbers.mts','tsconfig.json','package.json','tscircuit.config.json']:
    collect(R/n)
allow={str(p.relative_to(R)) for p in seen}
# Enforce the same separation when publishing from the GitHub root.
tracked=subprocess.check_output(['git','ls-files'],cwd=R,text=True).splitlines()
config=json.loads((R/'tscircuit.config.json').read_text())
config['ignoredFiles']=['research/**','solver-patches/**','scripts/**','checks/**','fab/**','dist/**',
    'node_modules/**','.git/**','**/__pycache__/**','**/*.py','**/*.pyc','index.circuit.json']+sorted(p for p in tracked if p not in allow)
(R/'tscircuit.config.json').write_text(json.dumps(config,indent=2)+'\n')
OUT.mkdir(parents=True,exist_ok=True)
for p in seen:
    q=OUT/p.relative_to(R);q.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,q)
readme='''# RK3566 module circuit source

Run `npm install`, `npm run build`, then `npm run fabricate` to generate Gerber/drill files in `dist/fabrication/gerbers/`.
This six-layer, 1.2 mm revision is under review and is not approved for ordering.
Simulation scripts, results and solver work are kept in the GitHub repository, outside this circuit package.
'''
(OUT/'README.md').write_text(readme)
manifest={str(p.relative_to(R)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(seen)}
(R/'research/hdmi-eco/si/circuit-package-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
print('Circuit-only source files:',len(manifest),'output:',OUT)
