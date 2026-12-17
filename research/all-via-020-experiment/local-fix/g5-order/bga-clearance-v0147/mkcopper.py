import json,sys
# usage: mkcopper.py new-circuit.json out-copper.json base-circuit-v0.1.46.json
A=json.load(open(sys.argv[3])); B=json.load(open(sys.argv[1]))
cu=json.load(open(__import__('os').path.join(__import__('os').path.dirname(__file__),'../../copper-g5.json')))
ta=[e for e in A if e['type']=='pcb_trace']; tb=[e for e in B if e['type']=='pcb_trace']
assert [e['pcb_trace_id'] for e in ta]==[e['pcb_trace_id'] for e in tb]
idx={(e['route'][0]['layer'],round(e['route'][0]['x']+16.5,3),round(e['route'][0]['y']-24,3),round(e['route'][-1]['x']+16.5,3),round(e['route'][-1]['y']-24,3)):i for i,e in enumerate(ta)}
ch=0
for t in cu['traces']:
    i=idx[(t['layer'],round(t['pts'][0]['x'],3),round(t['pts'][0]['y'],3),round(t['pts'][-1]['x'],3),round(t['pts'][-1]['y'],3))]
    new=[(p['x'],p['y']) for p in tb[i]['route']]
    if [(p['x'],p['y']) for p in ta[i]['route']]!=new: t['pts']=[{'x':round(x+16.5,6),'y':round(y-24,6)} for x,y in new]; ch+=1
va={e['pcb_via_id']:e for e in A if e['type']=='pcb_via'}; vm=0
for e in B:
    if e['type']=='pcb_via':
        o=va[e['pcb_via_id']]
        if (o['x'],o['y'])!=(e['x'],e['y']):
            h=[v for v in cu['vias'] if abs(v['x']-(o['x']+16.5))<1e-3 and abs(v['y']-(o['y']-24))<1e-3]; assert len(h)==1
            h[0]['x']=round(e['x']+16.5,6); h[0]['y']=round(e['y']-24,6); vm+=1
print('sim traces changed',ch,'vias moved',vm); json.dump(cu,open(sys.argv[2],'w'))
