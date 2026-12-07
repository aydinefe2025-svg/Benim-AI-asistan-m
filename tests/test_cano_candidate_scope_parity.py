import json
import tempfile
import unittest
from pathlib import Path
from core.agent_colony import AgentColony
from core.cano_autonomous_improvement import run_bounded_improvement_cycle

LESSON = "Use spectral calibration evidence carefully."
class Client:
    def __init__(self): self.calls=0
    def chat(self,model,system,prompt):
        self.calls+=1
        if "CANO improvement candidate." in system: return LESSON
        if "Critically review" in prompt: return "Check the calibration evidence."
        if "Revise your draft" in prompt: return "Calibration evidence checked in the fictional draft."
        return "improved" if LESSON in prompt else "baseline"

def suite(prefix, all_related=False):
    items=[]
    for i in range(5):
        related=all_related or i<3
        prompt=(f"Spectral calibration reference {prefix} {i}" if related
                else f"River sediment erosion {prefix} {i}")
        items.append({"case_id":f"{prefix}-{i}","prompt":prompt,
                      "expected":"improved" if related else "baseline"})
    return json.dumps(items)

class ScopeParityTests(unittest.TestCase):
    def test_candidate_scope_matches_real_approved_retrieval(self):
        with tempfile.TemporaryDirectory() as d:
            c=AgentColony(Path(d)/"fixture.sqlite")
            a=c.create_founder("research","Answer carefully.")
            b=c.spawn(a,"review","Check evidence.",approved=True)
            client=Client()
            r=run_bounded_improvement_cycle(c,a,b,"Inspect spectral calibration.",suite("p"),"p",
                client=client,model="fixture",holdout_cases_json=suite("h"),holdout_dataset_ref="h")
            self.assertEqual(r["status"],"review_pending")
            self.assertEqual(client.calls,44)
            self.assertEqual(r["benchmark"]["baseline_passed"],2)
            self.assertEqual(r["benchmark"]["candidate_passed"],5)
            self.assertEqual(r["holdout_benchmark"]["regressed_case_ids"],[])
            self.assertEqual(c.lessons(a),[])
            c.approve_feedback(r["feedback_id"],approved=True)
            self.assertEqual(c.run(a,"Spectral calibration reference",client=client,model="fixture")["output"],"improved")
            self.assertEqual(c.run(a,"River sediment erosion",client=client,model="fixture")["output"],"baseline")
    def test_candidate_does_not_bypass_top_five_retrieval_limit(self):
        with tempfile.TemporaryDirectory() as d:
            c=AgentColony(Path(d)/"fixture.sqlite")
            a=c.create_founder("research","Answer carefully.")
            b=c.spawn(a,"review","Check evidence.",approved=True)
            for i in range(5):
                c.feedback(a,"Spectral calibration reference",f"Check instrument record {i}.",f"fixture-{i}",accepted=True)
            client=Client()
            r=run_bounded_improvement_cycle(c,a,b,"Inspect spectral calibration.",suite("p",True),"p",
                client=client,model="fixture",holdout_cases_json=suite("h",True),holdout_dataset_ref="h")
            self.assertEqual(r["status"],"not_improved")
            self.assertEqual(client.calls,24)
            self.assertEqual(r["benchmark"]["candidate_passed"],0)
            self.assertEqual(len(c.lessons(a)),5)
if __name__=="__main__":unittest.main()
