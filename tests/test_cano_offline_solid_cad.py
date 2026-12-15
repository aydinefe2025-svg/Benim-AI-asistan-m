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
        for kind,params in (("unknown",[5]),("sphere",[0]),("box",[True,2,3]),("box",[0,2,3]),
            ("box",[math.inf,2,3]),("tube",[5,5,20]),("tube",[5,6,20]),
            ("tube",[5,4.99999,20]),("tube",[5,-1,20]),("tube",[5,1,10001])):
            with self.subTest(kind=kind,params=params),self.assertRaises(ValueError):
                m.validate_solid(kind,params)

    def test_additional_analytic_solids_and_parameter_bounds(self):
        m=self.module()
        for kind,params,volume in (
            ("cylinder",[5,12],300*math.pi),
            ("sphere",[3],36*math.pi),
            ("cone",[3,12],36*math.pi),
            ("frustum",[6,3,12],252*math.pi)):
            with self.subTest(kind=kind):
                result=m.validate_solid(kind,params)
                self.assertAlmostEqual(result["volume_mm3"],volume)
                self.assertEqual(result["dimensions_mm"],params)
                self.assertFalse(result["manufacturing_certified"])
        for kind,params in (
            ("cylinder",[3]),("sphere",[3,4]),("sphere",[True]),
            ("cone",[3,0]),("frustum",[3,3,12]),
            ("frustum",[3,6,12]),("frustum",[3,2.9999,12])):
            with self.subTest(kind=kind,params=params),self.assertRaises(ValueError):
                m.validate_solid(kind,params)

    def test_huge_integer_geometry_rejected_without_cad_import(self):
        m=self.module()
        for value in (10**1000, -(10**1000)):
            with self.subTest(sign=value>0),self.assertRaises(ValueError):
                m.export_step("sphere",[value])

    def test_invalid_geometry_rejected_before_loading_optional_cad_engine(self):
        m=self.module()
        with patch("builtins.__import__", wraps=__import__) as imports:
            with self.assertRaises(ValueError):
                m.export_step("tube",[5,5,20])
            self.assertFalse(any(c.args and c.args[0]=="cadquery" for c in imports.call_args_list))


@unittest.skipUnless(importlib.util.find_spec("streamlit"),"Streamlit required in dedicated offline acceptance")
class SolidCADPanelTests(unittest.TestCase):
    def test_signed_owner_step_menu_and_explicit_download(self):
        import json
        import os
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from streamlit.testing.v1 import AppTest
        from core.agent_colony import AgentColony
        with TemporaryDirectory() as tmp:
            db=Path(tmp)/"fixture.sqlite"
            c=AgentColony(db); agent=c.create_founder("Fixture","isolated")
            before=db.read_bytes()
            owner="oidc_"+"a"*64
            source=("import streamlit as st\n"
                    "from core.agent_colony import AgentColony\n"
                    "from core.cano_offline_workspace import render_offline_workspace\n"
                    f"c=AgentColony({str(db)!r})\n"
                    f"render_offline_workspace(st,c,{agent!r},owner_key=st.session_state.get('owner',{owner!r}))\n")
            with patch.dict(os.environ,{"CANO_OWNER_PROOF_MODE":"required","CANO_LOCAL_STEP_ENABLED":"1"}), \
                 patch("core.cano_local_solid.export_step",return_value=b"test-step") as export, \
                 patch.object(AgentColony,"run",side_effect=AssertionError("remote provider called")) as provider:
                app=AppTest.from_string(source).run()
                label="Yerel STEP katısı"
                self.assertIn(label,app.selectbox[0].options)
                app.selectbox[0].select(label).run()
                export.assert_not_called()
                app.button[0].click().run()
                self.assertFalse(app.exception,app.exception)
                self.assertFalse(app.error)
                self.assertEqual(json.loads(app.json[0].value)["volume_mm3"],6000)
                self.assertEqual(len(app.get("download_button")),1)
                export.assert_called_once_with("box",[10.0,20.0,30.0])
                app.session_state["owner"]="oidc_"+"b"*64
                app.run()
                self.assertFalse(app.json)
                self.assertFalse(app.get("download_button"))
                app.session_state["owner"]="anonymous"
                app.run()
                self.assertNotIn(label,app.selectbox[0].options)
                self.assertEqual(export.call_count,1)
                provider.assert_not_called()
            self.assertEqual(db.read_bytes(),before)
