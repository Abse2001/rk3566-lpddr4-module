set -e
T=/tmp/claude-0/-home-user/b9d79f2d-030e-532c-84b5-c3a79e3230d3/scratchpad/tp; S=/tmp/claude-0/-home-user/b9d79f2d-030e-532c-84b5-c3a79e3230d3/scratchpad
cd $T && python3 eco.py /workspace/rk3566-g5-board/index.circuit.json eco.circuit.json | head -1
cd /workspace/rk3566-g5-board && cp $S/silk/exp.mts _exp.mts && rm -rf $T/exp-eco && bun ./_exp.mts $T/eco.circuit.json $T/exp-eco; rm -f _exp.mts
cd $T && echo "== copper rules" && python3 ecocheck.py eco.circuit.json | grep -v touches
echo "== layer diff vs shipped" && (cd $S/silk && python3 -W ignore $T/cmpeco.py)
echo "== shorts" && (cd $S/gerbercheck && python3 gcheck_cj.py $T/eco.circuit.json $T/exp-eco | tail -2)
echo "== silk" && python3 -W ignore -c "
import sys; sys.path.insert(0,'.')
from geom2 import geom
s=geom('exp-eco/F_SilkScreen.gbr'); m=geom('exp-eco/F_Mask.gbr'); mb=geom('exp-base/F_Mask.gbr')
print('final silk vs new pad openings: %.3f mm (rule 0.15)'%s.distance(m.difference(mb.buffer(0.001))))
print('silk on any pad opening: final %.4f mm2 (base had %.4f)'%(s.intersection(m).area, geom('exp-base/F_SilkScreen.gbr').intersection(mb).area))"
python3 -W ignore render.py
