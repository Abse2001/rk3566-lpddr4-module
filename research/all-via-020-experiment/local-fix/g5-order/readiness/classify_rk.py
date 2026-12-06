import json,re,collections,sys
sys.path.insert(0,'local-fix'); import route1
from shapely.geometry import LineString,Point,box
from shapely.ops import unary_union
cu=json.load(open('local-fix/g5/rendered/copper.json')); P=json.load(open('local-fix/g5/rendered/pads.json'))
iss=json.load(open('local-fix/g5/simulations/rk-check-drc-issues.json'))['issues']
def net(c): return 'DDR_'+c
def cu_of(n,layer):
    g=[LineString([(p['x'],p['y']) for p in t['pts']]).buffer(t['w']/2,32) for t in cu['traces'] if t['net']==n and t['layer']==layer and len(t['pts'])>1]
    g+=[Point(v['x'],v['y']).buffer(v['d']/2,64) for v in cu['vias'] if v['net']==n]
    g+=[route1.pg(p) for p in P['pads'] if p['net']==n and p['layer']==layer]
    return unary_union(g)
def tr_of(n,layer):
    return unary_union([LineString([(p['x'],p['y']) for p in t['pts']]).buffer(t['w']/2,32) for t in cu['traces'] if t['net']==n and t['layer']==layer and len(t['pts'])>1])
out=collections.defaultdict(list)
for i in iss:
    c=i['code']
    if c=='different-net-trace-clearance':
        a,b,L=net(i['connectionName']),net(i['otherConnectionName']),i['layer']
        out[c].append((round(tr_of(a,L).distance(tr_of(b,L)),4),a,b,L))
    elif c=='trace-obstacle-clearance':
        a,L=net(i['connectionName']),i['layer']; t=tr_of(a,L)
        others=[route1.pg(p) for p in P['pads'] if p['layer']==L and p['net']!=a and route1.pg(p).distance(t)<0.4]
        others+=[Point(v['x'],v['y']).buffer(v['d']/2,64) for v in cu['vias']+[dict(v,net='GND') for v in P['footprintVias']] if v['net']!=a and Point(v['x'],v['y']).distance(t)<0.6]
        m=min((t.distance(o) for o in others),default=9)
        out[c].append((round(m,4),a,L,re.search(r'is ([0-9.]+)mm',i['message']).group(1)))
    else:
        out[c].append(i['connectionName'])
for c,v in out.items():
    print(c,len(v))
    if c!='disconnected-trace':
        v.sort(); print('  min actual gap',v[0],' count <0.10:',sum(x[0]<0.0999 for x in v),' count <0.09:',sum(x[0]<0.0899 for x in v))
        print('  smallest 5',v[:5])
    else: print(' ',sorted(set(v)))
