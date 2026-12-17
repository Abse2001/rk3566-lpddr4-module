# per-net copper connectivity: union every same-net copper piece that touches on a shared layer (vias join all layers)
import json,sys,collections
exec(open('verify2.py').read().split('def mins(O,idx):')[0].replace("cA,A=build","#"))
from shapely.strtree import STRtree
def islands(path):
    cj,O=build(path)
    O=[o for o in O if o['kind']!='npth']
    par=list(range(len(O)))
    def f(a):
        while par[a]!=a: par[a]=par[par[a]]; a=par[a]
        return a
    tree=STRtree([o['g'] for o in O])
    for i,o in enumerate(O):
        for j in tree.query(o['g'].buffer(o['r']+0.3)):
            if j<=i: continue
            q=O[j]
            if q['net']!=o['net'] or not (o['layers']&q['layers']): continue
            if o['g'].distance(q['g'])<=o['r']+q['r']+1e-6: par[f(i)]=f(j)
    res={}
    for net in {o['net'] for o in O if o['kind']=='pad' and o['net']}:
        pads=[i for i,o in enumerate(O) if o['kind']=='pad' and o['net']==net]
        res[net]=len({f(i) for i in pads})
    return res,cj
a,ca=islands(sys.argv[1]); b,cb=islands(sys.argv[2])
print('nets with pads:',len(a),len(b))
print('nets fully joined: before',sum(v==1 for v in a.values()),' after',sum(v==1 for v in b.values()))
print('nets whose pad groups changed:',{n:(a.get(n),b.get(n)) for n in set(a)|set(b) if a.get(n)!=b.get(n)})
print('split nets (same before and after):',{n:v for n,v in b.items() if v>1})
src=lambda c:[e for e in c if e['type'].startswith('source_')]
print('netlist (all source_* elements) identical:',src(ca)==src(cb))
sc={x['source_component_id']:x['name'] for x in cb if x['type']=='source_component'}
cm={x['pcb_component_id']:sc.get(x['source_component_id']) for x in cb if x['type']=='pcb_component'}
pads=lambda c,keep:[e for e in c if e['type'] in('pcb_smtpad','pcb_plated_hole','pcb_solder_paste') and keep(cm.get(e.get('pcb_component_id')))]
print('connector pads (J*) identical:',pads(ca,lambda n:(n or '').startswith('J'))==pads(cb,lambda n:(n or '').startswith('J')), ' connectors:',sorted({n for n in cm.values() if (n or '').startswith('J')}))
print('non-BGA pads identical:',pads(ca,lambda n:n not in('U1','U4','U6'))==pads(cb,lambda n:n not in('U1','U4','U6')))
print('components/placement identical:',[e for e in ca if e['type']=='pcb_component']==[e for e in cb if e['type']=='pcb_component'])
print('board outline/holes identical:',[e for e in ca if e['type'] in('pcb_board','pcb_hole')]==[e for e in cb if e['type'] in('pcb_board','pcb_hole')])
print('copper pours identical:',[e for e in ca if e['type']=='pcb_copper_pour']==[e for e in cb if e['type']=='pcb_copper_pour'])
ta=collections.Counter(e['type'] for e in ca); tb=collections.Counter(e['type'] for e in cb); print('element counts identical:',ta==tb)
