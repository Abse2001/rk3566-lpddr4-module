"""Build a separate reviewable circuit package from the final experimental geometry."""
from pathlib import Path
import json,math,shutil,sys,os
from shapely.geometry import Polygon,LineString
from geometry_inputs import apply_placement_moves
R=Path(__file__).resolve().parents[2];E=Path(__file__).resolve().parent;C=E/(sys.argv[1] if len(sys.argv)>1 else 'si-fix-d');P=Path(os.environ.get('BOARD_PACKAGE','/workspace/rk3566-experimental-board'));P.mkdir(exist_ok=True)
manifest=json.loads((R/'research/hdmi-eco/si/circuit-package-manifest.json').read_text())
for name in set(manifest)|{'tscircuit.config.json'}:
 f=P/name;f.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(R/name,f)
if not (P/'node_modules').exists():(P/'node_modules').symlink_to('/workspace/core/node_modules',target_is_directory=True)
base=json.loads((R/'research/hdmi-eco/eco-routed.json').read_text());cu=json.loads((C/'copper.json').read_text());planes=json.loads((C/'planes.json').read_text());st={t['net']:t['st'] for t in base['traces'] if t.get('st')}
placement_file=P/'source/design/placement.json'
placement_file.write_text(json.dumps(apply_placement_moves(json.loads(placement_file.read_text()),cu),indent=2)+'\n')
# Source trace IDs follow the stable port-to-net trace declaration order in index.tsx.
# CEC_PORT lacked st in the old fixture; never emit null, which silently drops copper.
for i,port in enumerate(base['ports']):st.setdefault(port['net'],f'source_trace_{i}')
d={'ports':base['ports'],'traces':[],'vias':[],'pours':[]}
for t in cu['traces']:d['traces'].append(dict(net=t['net'],st=st.get(t['net']),route=[dict(route_type='wire',x=p['x']-16.5,y=p['y']+24,width=t['w'],layer=t['layer']) for p in t['pts']]))
for v in cu['vias']:d['vias'].append(dict(net=v['net'],x=v['x']-16.5,y=v['y']+24,d=v['d'],hole=v['hole'],layers=['top','inner1','inner2','inner3','inner4','bottom']))
def keyhole(poly):
 ring=list(poly.exterior.coords)[:-1];holes=[list(r.coords)[:-1] for r in poly.interiors];holes.sort(key=lambda r:max(x for x,y in r),reverse=True);visible=poly.buffer(1e-8)
 for hole in holes:
  m=max(range(len(hole)),key=lambda i:hole[i][0]);M=hole[m];candidates=sorted(range(len(ring)),key=lambda i:math.dist(M,ring[i]));i=next((i for i in candidates if visible.covers(LineString([M,ring[i]]))),None)
  assert i is not None,'No visible bridge for a plane hole'
  point=ring[i];ring=ring[:i+1]+hole[m:]+hole[:m]+[M,point]+ring[i+1:]
 q=[dict(x=round(x-16.5,7),y=round(y+24,7)) for x,y in ring];back=Polygon([(p['x']+16.5,p['y']-24) for p in q]).buffer(0);assert back.symmetric_difference(poly).area<.001
 return q
for i,p in enumerate(planes):
 poly=Polygon([(p['x'],p['y']) for p in p['outer']], [[(p['x'],p['y']) for p in h] for h in p['holes']]).buffer(0)
 d['pours'].append(dict(net=p['net'],layer=p['layer'],outline=keyhole(poly)));print('converted plane',i+1,len(planes),flush=True)
(P/'board-data/experiment.json').write_text(json.dumps(d,separators=(',',':'))+'\n');(P/'board-data/index.ts').write_text('import data from "./experiment.json"\nexport const { ports, traces, vias, pours } = data\nexport default data\n')
# Remove unused old board-data chunks from the isolated package only.
for f in (P/'board-data').glob('*.ts'):
 if f.name!='index.ts':f.unlink()
pkg=json.loads((P/'package.json').read_text());pkg['name']='rk3566-lpddr4-module-local-via020-experiment';pkg['version']='0.1.33-experiment-via020';pkg['scripts']['fabricate']='npm run build && node --stack-size=4096 --import tsx export-gerbers.mts';(P/'package.json').write_text(json.dumps(pkg,indent=2)+'\n');cfg=json.loads((P/'tscircuit.config.json').read_text());cfg.pop('buildCommand',None);(P/'tscircuit.config.json').write_text(json.dumps(cfg,indent=2)+'\n')
(P/'README.md').write_text(f'Local experiment only. Not published or approved for ordering. Run npm run fabricate. Exact geometry and evidence directory: {C}\n')
(C/'experimental-board-data.json').write_text(json.dumps(d,separators=(',',':'))+'\n');print('Prepared local board package',P,flush=True)

# Stop fabrication if a manual trace or via is dropped by the circuit renderer.
build=P/'build.mts'
text=build.read_text().replace('const data = circuit.getCircuitJson()', 'const data = circuit.getCircuitJson()\nconst manual = JSON.parse(await (await import("node:fs/promises")).readFile(new URL("board-data/experiment.json", import.meta.url), "utf8"))\nif (data.filter((e: any) => e.type === "pcb_trace").length !== manual.traces.length) throw new Error("Manual copper dropped during rendering")\nif (data.some((e: any) => e.type === "source_failed_to_create_component_error")) throw new Error("Component creation failed")')
build.write_text(text)
