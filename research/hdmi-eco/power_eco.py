"""Authorized local SW1/FB1/VCC_3V3 ECO; no other routed net may change."""
import json,copy,math,heapq,sys
from pathlib import Path
import numpy as np
from shapely import points,distance
import geometry as G
from geometry import LineString,Point,unary_union,world
R=Path(__file__).resolve().parents[2];O=R/'research/hdmi-eco'
before=O/'hdmi-only-board-data.json'
if not before.exists():before.write_text((O/'eco-routed.json').read_text())
d=json.loads(before.read_text());G.D=d
st_by_net={}
for i,p in enumerate(d['ports']):st_by_net.setdefault(p['net'],'source_trace_'+str(i))
segs=[((13.95,-33.75),(13.95,-33.5),.15),((13.95,-33.5),(13.7,-33.25),.3),
      ((13.7,-33.25),(13.7,-33.15),.3),((13.7,-33.15),(13.25,-32.7),.6),
      ((13.25,-32.7),(13.1,-32.55),1.1)]
fbprefix=[(13.55,-33.75),(13.55,-33.65),(13.45,-33.55),(12,-33.55),(11.45,-32.9)]
oldvia=(13.659,-32.754);newvia=(12.625,-33.2)
def path(t):return [world(p) for p in t['route']]
def near(a,b):return math.dist(a,b)<1e-6
def trace(net,layer,w,pts):
    return {'net':net,'st':st_by_net[net],
            'route':[{'route_type':'wire','x':round(x-16.5,9),'y':round(y+24,9),'width':w,'layer':layer} for x,y in pts]}
swold=[t for t in d['traces'] if t['net']=='SW1'];assert len(swold)==1
fbold=next(t for t in d['traces'] if t['net']=='FB1');fp=path(fbold)
k=next(i for i,p in enumerate(fp) if near(p,fbprefix[-1]))
newfb=trace('FB1','top',.1,fbprefix+fp[k+1:])
vold=next(v for v in d['vias'] if v['net']=='VCC_3V3' and near(world(v),oldvia))
vnew=dict(vold,x=newvia[0]-16.5,y=newvia[1]+24)
vt=[t for t in d['traces'] if t['net']=='VCC_3V3' and any(near(p,oldvia) for p in path(t))]
assert len(vt)==2
removed=swold+[fbold]+vt
d['traces']=[t for t in d['traces'] if t not in removed]
d['vias']=[vnew if v is vold else v for v in d['vias']]
d['traces'] += [trace('SW1','top',w,[a,b]) for a,b,w in segs]+[newfb]
G.D=d
items=[i for i in G.items() if i[3]!='pour']

def route(layer,start,goal,w):
    obs=unary_union([g for l,n,g,k in items if l==layer and n!='VCC_3V3'])
    step=.025;x0,y0=11.0,-34.5;nx,ny=161,181
    obs=obs.intersection(G.box(x0-.5,y0-.5,x0+(nx-1)*step+.5,y0+(ny-1)*step+.5))
    xx,yy=np.meshgrid(x0+np.arange(nx)*step,y0+np.arange(ny)*step)
    free=distance(points(xx,yy),obs)>=w/2+.1002
    idx=lambda p:(round((p[0]-x0)/step),round((p[1]-y0)/step))
    s,e=idx(start),idx(goal)
    assert free[s[1],s[0]] and free[e[1],e[0]],(layer,'endpoint clearance',start,goal)
    dirs=[(1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1),(0,-1),(1,-1)]
    init=(s[0],s[1],-1);cost={init:0};prev={};heap=[(0,0,init)];last=None
    while heap:
        _,c,a=heapq.heappop(heap)
        if c>cost.get(a,1e9)+1e-9:continue
        if a[:2]==e:last=a;break
        for di,(dx,dy) in enumerate(dirs):
            bx,by=a[0]+dx,a[1]+dy
            if not(0<=bx<nx and 0<=by<ny) or not free[by,bx]:continue
            if dx and dy and not(free[a[1],bx] and free[by,a[0]]):continue
            b=(bx,by,di);nc=c+step*math.hypot(dx,dy)+(.04 if a[2]>=0 and a[2]!=di else 0)
            if nc+1e-9<cost.get(b,1e9):
                cost[b]=nc;prev[b]=a;h=step*math.hypot(bx-e[0],by-e[1]);heapq.heappush(heap,(nc+h,nc,b))
    assert last is not None,(layer,'no local route')
    pp=[]
    while last!=init:pp.append((x0+last[0]*step,y0+last[1]*step));last=prev[last]
    pp.append(start);pp.reverse();pp[-1]=goal
    # Remove only collinear vertices; preserve the exact searched path.
    clean=[]
    for p in pp:
        while len(clean)>1 and abs((clean[-1][0]-clean[-2][0])*(p[1]-clean[-1][1])-(clean[-1][1]-clean[-2][1])*(p[0]-clean[-1][0]))<1e-9:clean.pop()
        clean.append(tuple(round(x,9) for x in p))
    geom=LineString(clean).buffer(w/2,quad_segs=16)
    assert geom.distance(obs)>=.1-1e-6,(layer,geom.distance(obs))
    return clean

for t in vt:
    pp=path(t);layer=t['route'][0]['layer'];w=t['route'][0]['width']
    if near(pp[-1],oldvia):
        pp=pp[:-1];extension=route(layer,pp[-1],newvia,w);newpts=pp+extension[1:]
    else:
        assert near(pp[0],oldvia)
        pp=pp[1:];extension=route(layer,newvia,pp[0],w);newpts=extension+pp[1:]
    d['traces'].append(trace('VCC_3V3',layer,w,newpts))
    print(layer,'VCC_3V3 local connection',extension)

# Verify all new power copper against the unchanged routed geometry, before pour clipping.
G.D=d;fixed=[i for i in G.items() if i[3]!='pour']
old_routes={json.dumps(t['route'],sort_keys=True) for t in json.loads(before.read_text())['traces']}
newtr=[t for t in d['traces'] if json.dumps(t['route'],sort_keys=True) not in old_routes]
checks=[]
for t in newtr:
    g=LineString(path(t)).buffer(t['route'][0]['width']/2,quad_segs=16);layer=t['route'][0]['layer']
    bad=[(n,k,g.distance(h)) for l,n,h,k in fixed if l==layer and n!=t['net'] and g.distance(h)<.1-1e-6]
    assert not bad,(t['net'],bad[:5])
    checks.append({'net':t['net'],'layer':layer,'width':t['route'][0]['width'],'length_mm':LineString(path(t)).length})
for layer,net,g,kind in fixed:
    if net=='VCC_3V3':continue
    assert Point(newvia).buffer(vnew['d']/2).distance(g)>=.1-1e-6,(layer,net,kind)
(O/'eco-routed.json').write_text(json.dumps(d,separators=(',',':')))
(O/'si/power-eco.json').write_text(json.dumps({'authorized_nets':['SW1','FB1','VCC_3V3'],'removed_original_traces':removed,'old_via':vold,'new_via':vnew,'new_power_traces':checks,'pre_pour_clearance':'PASS'},indent=2)+'\n')
print('Power ECO saved; only SW1, FB1 and VCC_3V3 routes changed')
