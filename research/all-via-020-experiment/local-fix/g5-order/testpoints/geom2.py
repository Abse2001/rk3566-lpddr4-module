import math
from gerbonara import GerberFile
from gerbonara.utils import MM
import gerbonara.graphic_primitives as gp
from shapely.geometry import Point, LineString, Polygon, box
from shapely.ops import unary_union
from shapely import affinity
def shp(p):
    if isinstance(p,gp.Circle): return Point(p.x,p.y).buffer(p.r,32)
    if isinstance(p,gp.Line): return LineString([(p.x1,p.y1),(p.x2,p.y2)]).buffer(p.width/2,16)
    if isinstance(p,gp.Rectangle):
        g=box(p.x-p.w/2,p.y-p.h/2,p.x+p.w/2,p.y+p.h/2)
        return affinity.rotate(g,p.rotation,origin=(p.x,p.y),use_radians=True) if p.rotation else g
    if isinstance(p,gp.Arc):
        a0=math.atan2(p.y1-p.cy,p.x1-p.cx); a1=math.atan2(p.y2-p.cy,p.x2-p.cx); r=math.hypot(p.x1-p.cx,p.y1-p.cy)
        if p.clockwise:
            while a1>a0: a1-=2*math.pi
        else:
            while a1<a0: a1+=2*math.pi
        if abs(a1-a0)<1e-9: a1=a0+(-2*math.pi if p.clockwise else 2*math.pi)
        n=max(8,int(abs(a1-a0)*r/0.01))
        return LineString([(p.cx+r*math.cos(a0+(a1-a0)*k/n),p.cy+r*math.sin(a0+(a1-a0)*k/n)) for k in range(n+1)]).buffer(p.width/2,16)
    if isinstance(p,gp.ArcPoly): return Polygon(list(p.outline)).buffer(0)
    raise TypeError(type(p))
def geom(path):
    f=GerberFile.open(path); acc=None; batch=[]
    for o in f.objects:
        for p in o.to_primitives(MM):
            g=shp(p)
            if p.polarity_dark: batch.append(g)
            else:
                acc=unary_union(([acc] if acc is not None else [])+batch); batch=[]; acc=acc.difference(g)
    return unary_union(([acc] if acc is not None else [])+batch)
