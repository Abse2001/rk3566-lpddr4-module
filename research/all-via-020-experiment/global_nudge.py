"""Experimental coordinated local shove using sequential sparse linear programs.
Keeps trace topology, widths, layers, drill sizes and pads fixed. Never writes published inputs.
"""
from pathlib import Path
import json,math,sys,os,time
from collections import defaultdict
from contact_geometry import contact_halfplanes
from geometry_inputs import load_pads
import numpy as np
from scipy.optimize import linprog
from scipy.sparse import coo_matrix
from shapely.geometry import Point,LineString,box
from shapely.ops import nearest_points
from shapely.strtree import STRtree
R=Path(__file__).resolve().parents[2];E=Path(__file__).resolve().parent
cu=json.loads(Path(sys.argv[1]).read_text());dest=Path(sys.argv[2]);pd=load_pads(R,cu);pads=pd['pads'];vias=cu['vias']+[dict(v,net='GND',_fp=True) for v in pd['footprintVias']]
# Retained copper pads from merged ground drills are real fixed copper, not components.
for pi,pl in enumerate(cu.get('_extra_pours',[])):
 xs=[v['x'] for v in pl['outer']];ys=[v['y'] for v in pl['outer']];pads.append(dict(net=pl['net'],layer=pl['layer'],shape='circle',x=(min(xs)+max(xs))/2,y=(min(ys)+max(ys))/2,w=max(xs)-min(xs),h=max(ys)-min(ys),ref='EXTRA_COPPER_'+str(pi),names=[]))
coords=[];keys={};frozen=set();via_nodes=[];node_half=defaultdict(float)
MOVABLE={n for n in os.environ.get('MOVABLE_NETS','').split(',') if n}
# Optional targeted hard outer-hole constraints; all other outer candidates
# stay optimization slack and still face unchanged independent acceptance.
HARD_OUTER={int(n) for n in os.environ.get('HARD_OUTER_ORIG_VIAS','').split(',') if n} | set(cu.get('_hard_outer_orig_vias',[]))
def node(key,x,y):
 if key not in keys:keys[key]=len(coords);coords.append([x,y])
 return keys[key]
# Canonical via coordinates couple endpoint motion across every layer.
via_at={}
for i,v in enumerate(vias):
 k=node(('v',v['net'],round(v['x'],3),round(v['y'],3)),v['x'],v['y']);via_nodes.append(k);node_half[k]=max(node_half[k],v['d']/2)
 for l in ['top','inner1','inner2','inner3','inner4','bottom']:via_at[(v['net'],round(v['x'],3),round(v['y'],3),l)]=k
 if v.get('_fp') or v.get('_lock_position') or (MOVABLE and v['net'] not in MOVABLE):frozen.add(k)
trace_nodes=[]
for t in cu['traces']:
 ns=[]
 for q in t['pts']:
  key=(t['net'],round(q['x'],3),round(q['y'],3),t['layer']);k=via_at.get(key)
  if k is None:k=node(('t',)+key,q['x'],q['y'])
  ns.append(k);node_half[k]=max(node_half[k],t['w']/2)
  if MOVABLE and t['net'] not in MOVABLE:frozen.add(k)
 trace_nodes.append(ns)
xy=np.array(coords);origin=xy.copy();N=len(coords);padg=[]
if os.environ.get('LOCAL_BOX'):
 x0,y0,x1,y1=map(float,os.environ['LOCAL_BOX'].split(','))
 frozen.update(k for k,(x,y) in enumerate(coords) if not(x0<=x<=x1 and y0<=y<=y1))
for p in pads:padg.append(Point(p['x'],p['y']).buffer(p['w']/2,32) if p['shape']=='circle' else box(p['x']-p['w']/2,p['y']-p['h']/2,p['x']+p['w']/2,p['y']+p['h']/2))
# Anchor all existing pad contacts at trace vertices. Via-in-pad centres instead retain overlap constraints.
via_node_set=set(via_nodes);padcontact=[];pad_contact_tree=STRtree(padg)
for ti,t in enumerate(cu['traces']):
 for k in trace_nodes[ti]:
  if k in via_node_set:continue
  for pi in sorted(pad_contact_tree.query(Point(xy[k]).buffer(t['w']/2+1e-6))):
   p,g=pads[pi],padg[pi]
   if p['net']==t['net'] and p['layer']==t['layer'] and g.distance(Point(xy[k]))<=t['w']/2+1e-6:frozen.add(k);break
for vi,v in enumerate(vias):
 for pi in sorted(pad_contact_tree.query(Point(xy[via_nodes[vi]]).buffer(v['d']/2+1e-6))):
  p,g=pads[pi],padg[pi]
  if p['net']==v['net'] and g.distance(Point(xy[via_nodes[vi]]))<=v['d']/2+1e-6:padcontact.append((vi,pi))
segments=[]
for ti,t in enumerate(cu['traces']):
 for a,b in zip(trace_nodes[ti],trace_nodes[ti][1:]):
  if a!=b:segments.append(dict(a=a,b=b,layer=t['layer'],net=t['net'],w=t['w'],trace=ti))
print('nodes',N,'frozen',len(frozen),'segments',len(segments),'via-pad contacts',len(padcontact),flush=True)
MAXW=max(t['w'] for t in cu['traces']);MAXH=max(v['hole'] for v in vias);MAXD=max(v['d'] for v in vias)
step=float(os.environ.get('STEP','.04'));rounds=int(os.environ.get('ROUNDS','20'));hole=.2005;gap=.09995
for it in range(rounds):
 start=time.monotonic();row=[];col=[];val=[];rhs=[];soft=[];hard=[];diagnostic_rows={};closevias=set();violations=0
 def constraint(terms,required,penalty=None):
  # terms are coefficients of coordinate deltas; evaluate RHS externally.
  # This local mode optimizes only selected nets. Unchanged background is
  # validated by the independent full-board gate, not adjusted to solver margins.
  if MOVABLE and not any(k not in frozen and abs(c)>1e-12 for k,axis,c in terms):return
  if os.environ.get('DIAG_FIXED') and penalty is None and required < -1e-8 and all(k in frozen for k,axis,c in terms if abs(c)>1e-12):
   print('FIXED_INFEASIBLE',required,[(k,axis,c,xy[k].tolist()) for k,axis,c in terms],flush=True)
  idx=len(rhs)
  if os.environ.get('ELASTIC_DIAGNOSTIC') and penalty is None:
   import inspect
   caller=inspect.currentframe().f_back
   if caller.f_code.co_name=='sep':caller=caller.f_back
   diagnostic_rows[idx]=dict(line=caller.f_lineno,required=float(required),terms=[dict(node=k,axis=axis,coefficient=float(c),xy=xy[k].tolist(),frozen=k in frozen) for k,axis,c in terms if abs(c)>1e-12])
  for k,axis,c in terms:
   if abs(c)>1e-12:row.append(idx);col.append(2*k+axis);val.append(c)
  rhs.append(required)
  if penalty is not None:soft.append((idx,penalty))
 def sep(aa,bb,req,penalty=None):
  # aa/bb lists of (node,weight), or a fixed point for bb.
  A=sum(w*xy[k] for k,w in aa);B=np.array(bb) if isinstance(bb,np.ndarray) else sum(w*xy[k] for k,w in bb)
  d=A-B;dist=np.linalg.norm(d)
  if dist<1e-9:return
  n=d/dist;terms=[(k,j,-w*n[j]) for k,w in aa for j in (0,1)]
  if not isinstance(bb,np.ndarray):terms += [(k,j,w*n[j]) for k,w in bb for j in (0,1)]
  constraint(terms,dist-req,penalty)
 def interp(s,p):
  a,b=xy[s['a']],xy[s['b']];d=b-a;den=float(d@d);u=np.clip(float((p-a)@d)/den,0,1) if den>1e-18 else 0
  return [(s['a'],1-u),(s['b'],u)]
 geoms=[LineString([xy[s['a']],xy[s['b']]]) for s in segments];vpoints=[Point(xy[k]) for k in via_nodes];vtree=STRtree(vpoints)
 by=defaultdict(list)
 for si,s in enumerate(segments):by[s['layer']].append(si)
 # Via-hole constraints to all foreign segment copper and all foreign via copper.
 for vi,v in enumerate(vias):
  point=vpoints[vi];k=via_nodes[vi]
  for vj in vtree.query(point.buffer(hole+(v['hole']+MAXD)/2+2*step)):
   if vj<=vi or via_nodes[vi]==via_nodes[vj]:continue
   w=vias[vj]
   if w['net']==v['net']:
    if not os.environ.get('DRILL_ALL'):continue
    req=hole+(v['hole']+w['hole'])/2
   else:req=hole+max((v['hole']+w['d'])/2,(w['hole']+v['d'])/2)
   d=point.distance(vpoints[vj])
   if d<req+2*step:
    sep([(k,1)],[(via_nodes[vj],1)],req,None if os.environ.get('HARD_FACTORY_HOLES') else 1e5)
    if d<req-1e-4:violations+=1;closevias.update([vi,int(vj)])
 # Per-layer segment neighbours, via neighbours and pads.
 for l,ids in by.items():
  gs=[geoms[i] for i in ids];tree=STRtree(gs);pids=[i for i,p in enumerate(pads) if p['layer']==l];ptree=STRtree([padg[i] for i in pids])
  for li,si in enumerate(ids):
   s=segments[si];geom=geoms[si]
   for vi in vtree.query(geom.buffer(hole+MAXH/2+s['w']/2+2*step)):
    v=vias[vi]
    if v['net']==s['net']:continue
    req=hole+v['hole']/2+s['w']/2;dist=geom.distance(vpoints[vi])
    if dist<req+2*step:
     sep([(via_nodes[vi],1)],interp(s,xy[via_nodes[vi]]),req,None if os.environ.get('HARD_FACTORY_HOLES') else 1e5)
     if dist<req-1e-4:violations+=1;closevias.add(int(vi))
   for lj in tree.query(geom.buffer(gap+s['w']/2+MAXW/2+2*step)):
    sj=ids[lj];t=segments[sj]
    if sj<=si or s['net']==t['net']:continue
    req=gap+(s['w']+t['w'])/2;dist=geom.distance(geoms[sj])
    if dist<req+2*step:
     pa,pb=nearest_points(geom,geoms[sj]);sep(interp(s,np.array(pa.coords[0])),interp(t,np.array(pb.coords[0])),req)
   for pj in ptree.query(geom.buffer(s['w']/2+.2)):
    pi=pids[pj];p=pads[pi]
    if p['net']==s['net']:continue
    req=gap+s['w']/2;dist=geom.distance(padg[pi])
    if dist<req+2*step:
     pa,pb=nearest_points(geom,padg[pi]);sep(interp(s,np.array(pa.coords[0])),np.array(pb.coords[0]),req)
  for vi,v in enumerate(vias):
   for pj in ptree.query(vpoints[vi].buffer(v['d']/2+.2)):
    pi=pids[pj];p=pads[pi]
    if p['net']==v['net']:continue
    req=max(v['d']/2+gap,(v['hole']/2+hole) if (l.startswith('inner') or os.environ.get('STRICT_OUTER_PADS')) else 0);dist=vpoints[vi].distance(padg[pi])
    if dist<req+2*step:
     _,pb=nearest_points(vpoints[vi],padg[pi])
     if os.environ.get('STRICT_OUTER_PADS') and os.environ.get('SOFT_OUTER_DIAGNOSTIC') and not l.startswith('inner') and v.get('_orig_via_index') not in HARD_OUTER:
      # Keep the existing copper-spacing rule hard; diagnose/shove towards the
      # additional blanket outer hole margin without making step size a proof of infeasibility.
      sep([(via_nodes[vi],1)],np.array(pb.coords[0]),v['d']/2+gap)
      sep([(via_nodes[vi],1)],np.array(pb.coords[0]),req,float(os.environ.get('OUTER_WEIGHT','1e5')))
     else:sep([(via_nodes[vi],1)],np.array(pb.coords[0]),req)
 # Retain every original via-in-pad contact using a conservative inner overlap region.
 for vi,pi in padcontact:
  v=vias[vi];p=pads[pi];k=via_nodes[vi];r=v['d']/2-.006
  if k in frozen:continue
  for nx,ny,support in contact_halfplanes(p,r):
   constraint([(k,0,nx),(k,1,ny)],support-nx*(xy[k,0]-p['x'])-ny*(xy[k,1]-p['y']))
 # Hard board and mounting-hole bounds.
 bounds=[]
 for k in range(N):
  rr=node_half[k]+.25
  for axis,lo,hi in [(0,-3.5+rr,36.5-rr),(1,-51.5+rr,3.5-rr)]:
   if k in frozen:bounds.append((0,0))
   else:bounds.append((max(-step,lo-xy[k,axis]),min(step,hi-xy[k,axis])))
  for h in [(0,0),(33,0),(0,-48),(33,-48)]:
   if np.linalg.norm(xy[k]-h)<1.35+rr+2*step:sep([(k,1)],np.array(h,dtype=float),1.35+rr)
 # L1 movement objective; hole deficits may relax, copper-spacing constraints may not.
 M=2*N;numsoft=len(soft);c=np.r_[np.zeros(M),np.ones(M),np.array([w for _,w in soft])]
 for idx,(r,w) in enumerate(soft):row.append(r);col.append(2*M+idx);val.append(-1.)
 for v in range(M):
  for sign in [-1,1]:
   ri=len(rhs);row.extend([ri,ri]);col.extend([v,M+v]);val.extend([sign,-1]);rhs.append(0.)
 bounds += [(0,None)]*(M+numsoft)
 A=coo_matrix((val,(row,col)),shape=(len(rhs),len(c))).tocsr()
 print('iteration',it,'close vias',len(closevias),'constraints',len(rhs),'soft',numsoft,'assembly seconds',round(time.monotonic()-start,1),flush=True)
 result=linprog(c,A_ub=A,b_ub=np.array(rhs),bounds=bounds,method='highs',options={'time_limit':90})
 if not result.success:
  print('LP failed',result.message,flush=True)
  if os.environ.get('ELASTIC_DIAGNOSTIC') and diagnostic_rows:
   # Diagnostic relaxation only; never write its geometry or count it as passing.
   from scipy.sparse import hstack
   ids=list(diagnostic_rows);extra=coo_matrix((-np.ones(len(ids)),(ids,range(len(ids)))),shape=(len(rhs),len(ids))).tocsr()
   probe=linprog(np.r_[c,np.full(len(ids),1e7)],A_ub=hstack([A,extra]).tocsr(),b_ub=np.array(rhs),bounds=bounds+[(0,None)]*len(ids),method='highs',options={'time_limit':90})
   findings=[]
   if probe.success:
    for j,r in enumerate(ids):
     if probe.x[len(c)+j]>1e-7:findings.append(dict(slack_mm=float(probe.x[len(c)+j]),**diagnostic_rows[r]))
   findings.sort(key=lambda r:-r['slack_mm'])
   report=dict(classification='INFEASIBILITY DIAGNOSTIC ONLY. Hard constraints relaxed for identification, never acceptance or output geometry.',solver_message=probe.message,hard_constraint_slacks=findings)
   Path(os.environ.get('ELASTIC_REPORT',str(dest)+'.infeasible.json')).write_text(json.dumps(report,indent=2)+'\n')
   print('Diagnostic hard slacks',len(findings),[dict(slack_mm=r['slack_mm'],line=r['line']) for r in findings[:10]],flush=True)
  break
 delta=result.x[:M].reshape(-1,2);xy+=delta
 for ti,t in enumerate(cu['traces']):
  t['pts']=[dict(p) if k in frozen else dict(x=float(xy[k,0]),y=float(xy[k,1])) for p,k in zip(t['pts'],trace_nodes[ti])]
 for vi,v in enumerate(cu['vias']):
  if via_nodes[vi] not in frozen:v.update(x=float(xy[via_nodes[vi],0]),y=float(xy[via_nodes[vi],1]))
 temp=dest.with_suffix('.tmp');temp.write_text(json.dumps(cu)+'\n');temp.replace(dest)
 print('solved iteration',it,'max move',round(float(np.max(np.abs(delta))),6),'hole slack sum',round(float(sum(result.x[2*M:])),6),'seconds',round(time.monotonic()-start,1),flush=True)
 if np.max(np.abs(delta))<1e-6:break
