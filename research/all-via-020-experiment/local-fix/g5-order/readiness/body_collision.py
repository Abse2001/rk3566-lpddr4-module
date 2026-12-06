"""Real body collision for every courtyard-overlap pair: 0201 bodies at maximum size (0.63 x 0.33 mm) and nominal (0.60 x 0.30)."""
import json,collections,sys
from shapely.geometry import box
d=json.load(open(sys.argv[1])); by=collections.defaultdict(list)
for x in d: by[x['type']].append(x)
sc={x['source_component_id']:x for x in by['source_component']}; pc={x['pcb_component_id']:x for x in by['pcb_component']}
def body(i,L,W):
    p=pc[i];cx,cy=p['center']['x'],p['center']['y'];l,w=(L,W) if p['width']>p['height'] else (W,L)
    return box(cx-l/2,cy-w/2,cx+l/2,cy+w/2)
rows=[]
for x in by['pcb_courtyard_overlap_error']:
    a,b=x['pcb_component_ids']
    rows.append(dict(a=sc[pc[a]['source_component_id']]['name'],b=sc[pc[b]['source_component_id']]['name'],same_side=pc[a]['layer']==pc[b]['layer'],
        gap_max_body_mm=round(body(a,.63,.33).distance(body(b,.63,.33)),4),gap_nominal_mm=round(body(a,.6,.3).distance(body(b,.6,.3)),4)))
rows.sort(key=lambda r:r['gap_max_body_mm'])
print(json.dumps(dict(pairs=len(rows),colliding=sum(r['gap_max_body_mm']<=0 for r in rows),min_gap_max_body_mm=rows[0]['gap_max_body_mm'],rows=rows),indent=1))
