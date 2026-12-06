"""Fine single-trace router used by the local ECO scripts.
route(cu, P, net, layer, w, A, B, drop_traces, drop_vias, extra_vias) -> list of points or None
Obstacles: foreign copper on the layer (>= w/2 + 0.1), every foreign drilled hole (>= w/2 + 0.2), plus margin MG."""
import math, heapq, numpy as np
from scipy.ndimage import distance_transform_edt
from shapely import contains_xy
from shapely.geometry import Point, LineString, box
from shapely.ops import unary_union
MG = 0.0015
def pg(p): return Point(p["x"],p["y"]).buffer(p["w"]/2,32) if p["shape"]=="circle" else box(p["x"]-p["w"]/2,p["y"]-p["h"]/2,p["x"]+p["w"]/2,p["y"]+p["h"]/2)
def route(cu, P, net, layer, w, A, B, drop_traces=(), drop_vias=(), extra_vias=(), res=0.0025, pad=0.6, extra_geoms=(), relax=0.0, soft=(), pen=0.0):
    x0=min(A[0],B[0])-pad; x1=max(A[0],B[0])+pad; y0=min(A[1],B[1])-pad; y1=max(A[1],B[1])+pad
    region=box(x0,y0,x1,y1); nx=int((x1-x0)/res); ny=int((y1-y0)/res)
    X,Y=np.meshgrid(x0+(np.arange(nx)+.5)*res, y0+(np.arange(ny)+.5)*res)
    cu_g=[pg(p) for p in P["pads"] if p["layer"]==layer and (p["net"] is None or p["net"]!=net)]
    cu_g+=[LineString([(q["x"],q["y"]) for q in t["pts"]]).buffer(t["w"]/2,16) for i,t in enumerate(cu["traces"]) if i not in drop_traces and t["layer"]==layer and t["net"]!=net and len(t["pts"])>1]
    cu_g+=[g for (nn,l,g) in extra_geoms if l==layer and nn!=net]
    vias=[v for i,v in enumerate(cu["vias"]) if i not in drop_vias]+[dict(v,net="GND") for v in P["footprintVias"]]+list(extra_vias)
    cu_g+=[Point(v["x"],v["y"]).buffer(v["d"]/2,32) for v in vias if v["net"]!=net]
    holes=[Point(v["x"],v["y"]).buffer(v["hole"]/2,32) for v in vias if v["net"]!=net]
    def mk(gs):
        gs=[g for g in gs if g.intersects(region)]
        return contains_xy(unary_union(gs),X,Y) if gs else np.zeros((ny,nx),bool)
    D=distance_transform_edt(~mk(cu_g))*res; H=distance_transform_edt(~mk(holes))*res
    free=(D>=w/2+.1+MG+res*0.71)&(H>=w/2+.2+MG+res*0.71-relax)
    SOFT=mk([g for (l,g) in soft if l==layer]) if soft else np.zeros((ny,nx),bool)
    cell=lambda p:(int((p[0]-x0)/res),int((p[1]-y0)/res)); pt=lambda c:(x0+(c[0]+.5)*res,y0+(c[1]+.5)*res)
    ca,cb=cell(A),cell(B)
    # let the end points reach the grid: open a small disc around each end (exact check judges the result)
    for c in (ca,cb):
        for dx in range(-8,9):
            for dy in range(-8,9):
                if dx*dx+dy*dy<=64 and 0<=c[0]+dx<nx and 0<=c[1]+dy<ny: free[c[1]+dy,c[0]+dx]=True
    if not free[ca[1],ca[0]] or not free[cb[1],cb[0]]: return None
    dirs=[(1,0),(-1,0),(0,1),(0,-1),(1,1),(1,-1),(-1,1),(-1,-1)]
    g={ca:0}; prev={}; h=lambda c:math.dist(c,cb); pq=[(h(ca),0,ca,None)]; seen=set()
    while pq:
        f,gc,c,d0=heapq.heappop(pq)
        if c in seen: continue
        seen.add(c)
        if c==cb: break
        for d in dirs:
            n=(c[0]+d[0],c[1]+d[1])
            if not(0<=n[0]<nx and 0<=n[1]<ny) or not free[n[1],n[0]] or n in seen: continue
            cost=gc+math.hypot(*d)*(1+pen*SOFT[n[1],n[0]])+(0.6 if d0 is not None and d!=d0 else 0)
            if cost<g.get(n,1e18): g[n]=cost; prev[n]=c; heapq.heappush(pq,(cost+h(n),cost,n,d))
    if cb not in seen: return None
    path=[cb]
    while path[-1]!=ca: path.append(prev[path[-1]])
    path=path[::-1]; pts=[A]+[pt(c) for c in path[1:-1]]+[B]
    def clear(p,q):
        m=max(2,int(math.dist(p,q)/(res/2)))
        for k in range(m+1):
            c=cell((p[0]+(q[0]-p[0])*k/m,p[1]+(q[1]-p[1])*k/m))
            if not(0<=c[0]<nx and 0<=c[1]<ny) or not free[c[1],c[0]]: return False
        return True
    s=[pts[0]]; i=0
    while i<len(pts)-1:
        j=len(pts)-1
        while j>i+1 and not clear(pts[i],pts[j]): j-=1
        s.append(pts[j]); i=j
    return s

from shapely.strtree import STRtree
def obstacles(cu, P, net, layer, drop_traces=(), drop_vias=(), extra_vias=(), extra_geoms=()):
    cu_g=[pg(p) for p in P["pads"] if p["layer"]==layer and (p["net"] is None or p["net"]!=net)]
    cu_g+=[LineString([(q["x"],q["y"]) for q in t["pts"]]).buffer(t["w"]/2,32) for i,t in enumerate(cu["traces"]) if i not in drop_traces and t["layer"]==layer and t["net"]!=net and len(t["pts"])>1]
    cu_g+=[g for (nn,l,g) in extra_geoms if l==layer and nn!=net]
    vias=[v for i,v in enumerate(cu["vias"]) if i not in drop_vias]+[dict(v,net="GND") for v in P["footprintVias"]]+list(extra_vias)
    cu_g+=[Point(v["x"],v["y"]).buffer(v["d"]/2,64) for v in vias if v["net"]!=net]
    holes=[(v["x"],v["y"],v["hole"]/2) for v in vias if v["net"]!=net]
    return cu_g, holes
def slack(pts, w, cu_g, holes, tree=None):
    """min over segments of (gap to copper - 0.1, gap to hole edge - 0.2), exact (holes analytic)."""
    ls=LineString(pts); m=9.0
    cand=tree.query(ls.buffer(w/2+0.3)) if tree is not None else range(len(cu_g))
    for k in cand: m=min(m, ls.distance(cu_g[k])-w/2-0.1)
    for (hx,hy,r) in holes:
        if ls.distance(Point(hx,hy))<r+w/2+0.4: m=min(m, ls.distance(Point(hx,hy))-r-w/2-0.2)
    return m
def optimize(pts, w, cu_g, holes, iters=400, fixed_ends=True):
    """Coordinate search on interior vertices to maximise the minimum exact slack."""
    tree=STRtree(cu_g); pts=[tuple(p) for p in pts]; best=slack(pts,w,cu_g,holes,tree); step=0.004
    while step>2e-5 and iters>0:
        improved=False
        for i in range(1 if fixed_ends else 0, len(pts)-1 if fixed_ends else len(pts)):
            for dx,dy in ((step,0),(-step,0),(0,step),(0,-step),(step,step),(-step,-step),(step,-step),(-step,step)):
                q=list(pts); q[i]=(pts[i][0]+dx,pts[i][1]+dy); s=slack(q,w,cu_g,holes,tree); iters-=1
                if s>best+1e-7: best=s; pts=q; improved=True
        if not improved: step/=2
    return pts, best
