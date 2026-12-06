"""Geometry-derived circuit topology (copied from research/hdmi-eco/topology_channel.py).
Changes: line impedance/delay from the 2D field solver (field2d.py), wire edges keep
their segment coordinates (for pair coupling and crosstalk), and edges note carrier copper."""
import json,math,heapq,collections
from pathlib import Path
from shapely.geometry import Point,LineString,box
LAYERS={'top':0,'inner1':.111,'inner2':.227,'inner3':.975,'inner4':1.090,'bottom':1.181}
def microstrip(w,h=.0764,er=3.91,t=.035):
    we=w+t/math.pi*math.log(4*math.e/math.sqrt((t/h)**2+(t/(w*math.pi+1.1*t*math.pi))**2))*(1+1/er)/2
    u=we/h;a=1+math.log((u**4+(u/52)**2)/(u**4+.432))/49+math.log(1+(u/18.1)**3)/18.7
    b=.564*((er-.9)/(er+3))**.053;ee=((er+1)/2+(er-1)/2*(1+10/u)**(-a*b))*1.04
    f=6+(2*math.pi-6)*math.exp(-(30.666/u)**.7528)
    return 60/math.sqrt(ee)*math.log(f/u+math.sqrt(1+(2/u)**2)),1000*math.sqrt(ee)/299.792458
import field2d
CARRIER_STACK=dict(t=.035,below=[(.09,4.5)],above=None)
def model(w,layer,carrier=False):
    s=field2d.single('top' if carrier else layer,w,carrier=CARRIER_STACK if carrier else None)
    return s['z0'],s['ps_mm']
def model_old(w,layer,carrier=False):
    if carrier:return microstrip(w,.09,4.5)
    if layer in ['top','bottom']:return microstrip(w)
    ee=(4.36/.1+4.35/.7328)/(1/.1+1/.7328)
    z=80/math.sqrt(ee)*math.log(1.9*(.2+.0152)/(.8*w+.0152))*(1-.1/(4*(.1+.7328+.0152)))
    return z,1000*math.sqrt(ee)/299.792458
def pad_shape(p):
    return Point(p['x'],p['y']).buffer(p['w']/2) if p['shape']=='circle' else box(p['x']-p['w']/2,p['y']-p['h']/2,p['x']+p['w']/2,p['y']+p['h']/2)

class Channel:
    def __init__(self,cu,pads,net,prefix,carrier=False):
        self.nodes={};self.edges=[];self.pads={};self.net=net;self.prefix=prefix;self.carrier=carrier
        z=cu.get('z',LAYERS);self.z=z
        def node(key):
            if key not in self.nodes:self.nodes[key]=prefix+str(len(self.nodes))
            return self.nodes[key]
        def at(x,y,l):return node((round(x,7),round(y,7),l))
        def edge(a,b,kind,**kw):
            if a!=b:self.edges.append(dict(a=a,b=b,kind=kind,**kw))
        self.node=node;self.at=at;self.edge=edge
        vs=[v for v in cu['vias'] if v['net']==net]
        ps=[p for p in pads if p['net']==net]
        for p in ps:self.pads[p['ref']]=node(('pad',p['ref'],p['names'][0]))
        self.pad_names={p['ref']:p['names'][0] for p in ps}
        self.via_nodes=[]
        for vi,v in enumerate(vs):
            ls=sorted(z,key=z.get);nn=[at(v['x'],v['y'],l) for l in ls];self.via_nodes.append(nn)
            for la,lb,a,b in zip(ls,ls[1:],nn,nn[1:]):
                edge(a,b,'via',length=abs(z[la]-z[lb]),td=abs(z[la]-z[lb])*6.96,z0=45,vi=vi)
            for p in ps:
                if pad_shape(p).intersects(Point(v['x'],v['y']).buffer(v['d']/2)):
                    le=math.hypot(p['x']-v['x'],p['y']-v['y']);zz,psmm=model(min(p['w'],p['h']),p['layer'],carrier)
                    edge(self.pads[p['ref']],at(v['x'],v['y'],p['layer']),'pad' if le>1e-5 else 'contact',length=le,td=le*psmm,z0=zz,width=min(p['w'],p['h']),layer=p['layer'])
        for ti,t in enumerate(cu['traces']):
            if t['net']!=net:continue
            l=t['layer'];w=t['w'];zz,psmm=model(w,l,carrier)
            for aa,bb in zip(t['pts'],t['pts'][1:]):
                a=(aa['x'],aa['y']);b=(bb['x'],bb['y']);line=LineString([a,b]);length=line.length
                if length<1e-9:continue
                cuts={0.:[],1.:[]}
                for v in vs:
                    vp=Point(v['x'],v['y'])
                    if line.distance(vp)<=v['d']/2+w/2+1e-7:
                        u=line.project(vp)/length;cuts.setdefault(u,[]).append(at(v['x'],v['y'],l))
                for p in ps:
                    if p['layer']!=l or not pad_shape(p).intersects(line.buffer(w/2)):continue
                    u=line.project(Point(p['x'],p['y']))/length
                    pt=line.interpolate(u,normalized=True);le=pt.distance(Point(p['x'],p['y']));zzp,pp=model(min(p['w'],p['h']),l,carrier)
                    cuts.setdefault(u,[])
                    edge(at(pt.x,pt.y,l),self.pads[p['ref']],'pad' if le>1e-5 else 'contact',length=le,td=le*pp,z0=zzp,width=min(p['w'],p['h']),layer=l)
                last=None;last_u=None
                for u,contacts in sorted(cuts.items()):
                    pt=line.interpolate(u,normalized=True);n=at(pt.x,pt.y,l)
                    for q in contacts:edge(n,q,'contact')
                    if last is not None:
                        le=(u-last_u)*length
                        p0=line.interpolate(last_u,normalized=True)
                        edge(last,n,'wire',length=le,td=le*psmm,z0=zz,width=w,layer=l,segs=[(p0.x,p0.y,pt.x,pt.y)],carrier=carrier)
                    last,last_u=n,u
        # Ideal conductive contacts identify a metal junction. They do not turn a
        # shunt into series line length; pad spreading capacitance is swept separately.
        parent={n:n for n in self.nodes.values()}
        def root(n):
            while parent[n]!=n:parent[n]=parent[parent[n]];n=parent[n]
            return n
        for e in self.edges:
            if e['kind']=='contact':parent[root(e['a'])]=root(e['b'])
        for e in self.edges:e['a'],e['b']=root(e['a']),root(e['b'])
        self.edges=[e for e in self.edges if e['kind']!='contact' and e['a']!=e['b']]
        self.pads={k:root(v) for k,v in self.pads.items()};self.via_nodes=[[root(n) for n in ns] for ns in self.via_nodes]
        protected=set(self.pads.values())|{n for ns in self.via_nodes for n in ns}
        # Fold plain degree-two wire vertices, while keeping junctions and all via stubs.
        while True:
            adj=collections.defaultdict(list)
            for i,e in enumerate(self.edges):adj[e['a']].append(i);adj[e['b']].append(i)
            hit=None
            for n,es in adj.items():
                if n in protected or len(es)!=2:continue
                a,b=(self.edges[i] for i in es)
                if a['kind']==b['kind']=='wire' and a['layer']==b['layer'] and a['width']==b['width']:
                    hit=(n,es,a,b);break
            if hit is None:break
            n,es,a,b=hit;new=dict(a,a=a['b'] if a['a']==n else a['a'],b=b['b'] if b['a']==n else b['a'],length=a['length']+b['length'],td=a['td']+b['td'],segs=a['segs']+b['segs'])
            self.edges=[e for i,e in enumerate(self.edges) if i not in es]+[new]
    def main_path(self,source,sink):
        s,e=self.pads[source],self.pads[sink];adj=collections.defaultdict(list)
        for i,q in enumerate(self.edges):
            for a,b in [(q['a'],q['b']),(q['b'],q['a'])]:adj[a].append((b,q['td'],i))
        best={s:0};prev={};heap=[(0,s)]
        while heap:
            d,a=heapq.heappop(heap)
            if d!=best[a]:continue
            for b,w,i in adj[a]:
                nd=d+w
                if nd<best.get(b,1e30):best[b]=nd;prev[b]=(a,i);heapq.heappush(heap,(nd,b))
        assert e in best,(self.net,source,sink,'disconnected topology')
        used=[];n=e
        while n!=s:n,i=prev[n];used.append(i)
        path=[self.edges[i] for i in used]
        # Every electrical component of the net must join this path; dangling via
        # barrel ends and ESD pads are allowed branches, isolated copper is not.
        for n in self.pads.values():assert n in best,(self.net,'unreachable pad',n)
        assert all(q['a'] in best and q['b'] in best for q in self.edges),(self.net,'isolated copper')
        return {'wire_mm':sum(q['length'] for q in path if q['kind']=='wire'),'pad_mm':sum(q['length'] for q in path if q['kind']=='pad'),'barrel_mm':sum(q['length'] for q in path if q['kind']=='via'),'propagation_ps':best[e],'edges':len(path),'network_edges':len(self.edges)}
    def spice(self,case,scale=1.,loss=1.,via_cap=.3):
        lines=[]
        for i,e in enumerate(self.edges):
            a,b=e['a'],e['b'];td=e['td']*scale;z=e['z0'];label=self.prefix+str(i)
            if e['kind']=='wire' and td>=5:
                # T element retains distributed delay. Copper DC loss is in series;
                # loss is a sensitivity multiplier, not a fitted skin-effect model.
                mid=label+'r';rho=1.72e-5;thick=.035 if e['layer'] in ['top','bottom'] else .0152
                r=rho*e['length']/(e['width']*thick)*loss
                lines += [f'R{label} {a} {mid} {max(r,1e-5):.9g}',f'T{label} {mid} 0 {b} 0 Z0={z:.8g} TD={td:.8g}p']
            else:
                # Electrically short wire / barrel section: pi L-C equivalent.
                mid=label+'m';ll=max(z*td*.001,1e-6);cc=max(td/z/2,1e-9)
                lines += [f'R{label} {a} {mid} .001',f'L{label} {mid} {b} {ll:.9g}n',f'C{label}a {a} 0 {cc:.9g}p',f'C{label}b {b} 0 {cc:.9g}p']
        for i,ns in enumerate(self.via_nodes):
            for j,n in enumerate(ns):lines.append(f'C{self.prefix}pad{i}_{j} {n} 0 {via_cap/len(ns):.9g}p')
        return lines
