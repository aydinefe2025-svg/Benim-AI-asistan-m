"""Local parametric solid CAD export contracts, no optional CAD import for invalid inputs."""
import importlib.util
import math
import unittest
from unittest.mock import patch


class SolidCADContracts(unittest.TestCase):
    def module(self):
        self.assertIsNotNone(importlib.util.find_spec("core.cano_local_solid"),"Parametric solid exporter missing")
        from core import cano_local_solid
        return cano_local_solid

    def test_bounded_box_and_hollow_cylinder_parameters(self):
        m=self.module()
        box=m.validate_solid("box",[10,20,30])
        self.assertEqual(box["dimensions_mm"],[10,20,30])
        self.assertEqual(box["volume_mm3"],6000)
        tube=m.validate_solid("tube",[10,5,20])
        self.assertAlmostEqual(tube["volume_mm3"],1500*math.pi)
        self.assertEqual(tube["dimensions_mm"],[10,5,20])
        for kind,params in (("sphere",[5]),("box",[True,2,3]),("box",[0,2,3]),
            ("box",[math.inf,2,3]),("tube",[5,5,20]),("tube",[5,6,20]),
            ("tube",[5,4.99999,20]),("tube",[5,-1,20]),("tube",[5,1,10001])):
            with self.subTest(kind=kind,params=params),self.assertRaises(ValueError):
                m.validate_solid(kind,params)

    def test_invalid_geometry_rejected_before_loading_optional_cad_engine(self):
        m=self.module()
        with patch("builtins.__import__", wraps=__import__) as imports:
            with self.assertRaises(ValueError):
                m.export_step("tube",[5,5,20])
            self.assertFalse(any(c.args and c.args[0]=="cadquery" for c in imports.call_args_list))
