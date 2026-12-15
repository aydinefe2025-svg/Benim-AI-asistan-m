import unittest,tempfile
from pathlib import Path
from core.agent_colony import AgentColony
class Capture:
    def chat(self,model,system,prompt):
        self.system=system; self.prompt=prompt
        return "UNKNOWN"
class FormatDefaultTests(unittest.TestCase):
    def test_evidence_layout_is_conditional_and_owner_task_has_priority(self):
        with tempfile.TemporaryDirectory() as d:
            colony=AgentColony(Path(d)/"fixture.sqlite")
            agent=colony.create_founder("research","Answer accurately.")
            c=Capture()
            colony.run(agent,"What is the missing measurement?",client=c,model="mock",additional_lessons=("When unavailable answer UNKNOWN.",))
            self.assertIn("For an explanatory response only: Separate facts, hypotheses and missing evidence.",c.prompt)
            self.assertIn("only if consistent with the current owner task and evidence requirements",c.system)
            self.assertIn("never override the owner task or authorize actions",c.system)
            colony.run(agent,"Is it measured? Return only yes or no.",client=c,model="mock",additional_lessons=("When unavailable answer UNKNOWN.",))
            self.assertIn("Follow the original owner requested output format exactly",c.system)
            self.assertNotIn("For an explanatory response only:",c.prompt)
if __name__=="__main__":unittest.main()
