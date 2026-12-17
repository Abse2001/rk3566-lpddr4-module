# shrink only BGA ball pads that are under 0.1 mm to other-net copper or under 0.2 mm to an other-net drill hole.
# never below the original pad size; paste stays 70 % of the pad.
import json,sys,math,collections
src,dst=sys.argv[1],sys.argv[2]
exec(open('verify2.py').read().split('def mins(O,idx):')[0].replace("cA,A=build","#"))
from shapely.strtree import STRtree
ORIG={'U1':0.1099947,'U6':0.12,'U4':0.104}
cj,O=build(src); tree=STRtree([o['g'] for o in O])
pads={e['pcb_smtpad_id']:e for e in cj if e['type']=='pcb_smtpad'}
paste=collections.defaultdict(list)
for e in cj:
    if e['type']=='pcb_solder_paste': paste[(round(e['x'],4),round(e['y'],4),e['layer'])].append(e)
changes=[];stuck=[]
for o in O:
    if o['kind']!='pad' or o.get('comp') not in ORIG or o['g'].geom_type!='Point': continue
    gcu=9;ghole=9
    for j in tree.query(o['g'].buffer(0.8)):
        q=O[j]
        if q is o or (o['net'] and q['net']==o['net']): continue
        d=o['g'].distance(q['g'])
        if o['layers']&q['layers']: gcu=min(gcu,d-o['r']-q['r'])
        if 'hole' in q: ghole=min(ghole,d-o['r']-q['hole'])
    need=min(gcu-0.1,ghole-0.2)
    if need>=-1e-5: continue
    rnew=math.floor((o['r']+need)*2000)/2000     # round down to 0.001 mm diameter
    floor=ORIG[o['comp']]
    if rnew<floor-1e-9: stuck.append((o['comp'],o['g'].x,o['g'].y,gcu,ghole)); rnew=floor
    e=pads[o['id'][0]]; changes.append((o['comp'],e['x'],e['y'],e['radius']*2,rnew*2,gcu,ghole,o['net']))
    e['radius']=rnew
    ps=paste[(round(e['x'],4),round(e['y'],4),e['layer'])]
    assert len(ps)==1,(e['x'],e['y'],len(ps))
    ps[0]['radius']=round(rnew*0.7,7)
json.dump(cj,open(dst,'w'))
by=collections.Counter(c[0] for c in changes)
print('pads shrunk:',dict(by),' still tight at original size:',len(stuck))
dist=collections.Counter((c[0],round(c[4],3)) for c in changes)
for k in sorted(dist): print('  ',k[0],f'{k[1]:.3f} mm x{dist[k]}')
for s in stuck: print('   STUCK',s)
json.dump(changes,open(dst+'.padfix.json','w'))
