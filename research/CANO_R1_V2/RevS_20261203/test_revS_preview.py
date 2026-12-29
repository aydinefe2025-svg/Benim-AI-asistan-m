import pathlib,tempfile,unittest,json
import numpy as np
import trimesh
from build_revS_previews import build
R=pathlib.Path(__file__).resolve().parent
SOURCE=R/'source/R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb'
class TestSPreview(unittest.TestCase):
 def test_three_reference_variants(self):
  with tempfile.TemporaryDirectory() as d:
   files=build(SOURCE,d)
   self.assertEqual(len(files),3)
   for f in files:
    scene=trimesh.load(str(pathlib.Path(d)/f['glb']),force='scene')
    self.assertEqual(len(scene.graph.nodes_geometry),46)
    mesh=scene.geometry[scene.graph['MOTOR_REFERENCE_ENVELOPE_ONLY'][1]]
    b=mesh.extents
    self.assertTrue(np.allclose(np.sort(b),np.sort(f['dims_xyz_mm']),atol=0.05))
    self.assertTrue((pathlib.Path(d)/f['step']).stat().st_size>1000)
    self.assertTrue(f['reference_only_not_machining_geometry'])
 def test_corrupted_source_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   p=pathlib.Path(d)/'bad.glb';p.write_bytes(SOURCE.read_bytes()[:-1]+b'x')
   with self.assertRaises(ValueError):build(p,pathlib.Path(d)/'out')
if __name__=='__main__':unittest.main()