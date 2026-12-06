import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[3]/'source/si'))
from reference_planes import nearest_reference_layer
class ReferenceSelection(unittest.TestCase):
 def test_12mm_uses_ground_below(self):
  z={'inner2':.227,'inner3':.975,'inner4':1.090};self.assertEqual(nearest_reference_layer('inner3',z,['inner2','inner4']),'inner4')
 def test_16mm_uses_closer_plane_above(self):
  z={'inner2':.727,'inner3':.841,'inner4':1.457};self.assertEqual(nearest_reference_layer('inner3',z,['inner2','inner4']),'inner2')
 def test_missing_plane_is_not_pass(self):
  with self.assertRaises(ValueError):nearest_reference_layer('inner3',{'inner3':.975},[])
if __name__=='__main__':unittest.main()
