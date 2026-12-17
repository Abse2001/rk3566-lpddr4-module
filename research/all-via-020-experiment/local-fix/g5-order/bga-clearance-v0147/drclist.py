import json,sys,collections
src=open('verify2.py').read().split('def mins(O,idx):')[0]
exec(src.replace("cA,A=build","#"))
from shapely.strtree import STRtree
def items(path):
    cj,O=build(path); tree=STRtree([o['g'] for o in O]); out=set()
    for i,o in enumerate(O):
        for j in tree.query(o['g'].buffer(0.6)):
            if j<=i: continue
            q=O[j]; d=o['g'].distance(q['g'])
            def rec(kind,val,rule):
                if val<rule-1e-4: out.add((kind,o['kind'],o['net'],q['kind'],q['net'],round(o['g'].centroid.x,2),round(o['g'].centroid.y,2),round(val,4)))
            if 'hole' in o and 'hole' in q: rec('hole-hole',d-o['hole']-q['hole'],0.2)
            if o['net'] and q['net']==o['net']: continue
            if o['kind']=='pour' and q['kind']=='pour': continue
            if o['layers']&q['layers']: rec('copper',d-o['r']-q['r'],0.1)
            if 'hole' in q and o['kind']!='npth': rec('hole-copper',d-o['r']-q['hole'],0.2)
            if 'hole' in o and q['kind']!='npth': rec('hole-copper',d-q['r']-o['hole'],0.2)
    return out
