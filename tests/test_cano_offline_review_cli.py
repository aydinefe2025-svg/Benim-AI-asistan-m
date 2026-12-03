from pathlib import Path
import hashlib
import json
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from core.agent_colony import AgentColony

ROOT=Path(__file__).resolve().parents[1]

class OfflineCommandTest(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.source=self.root/"copy.sqlite"
        self.journal=self.root/"journal.sqlite"
        colony=AgentColony(self.source)
        self.agent=colony.create_founder("local","fixture only")
        colony.feedback(self.agent,"synthetic task","synthetic lesson","synthetic evidence")
        colony.feedback(self.agent,"other task","other lesson","other evidence",accepted=True)

    def cmd(self,*args,source=None,journal=None):
        return subprocess.run([sys.executable,"-m","scripts.cano_offline_review",
            "--source-db",str(source or self.source),"--journal",str(journal or self.journal),
            "--scope","synthetic-owner","--agent",self.agent,"--job","demo",*args],
            cwd=ROOT,text=True,capture_output=True,timeout=8)

    def test_cli_three_processes_no_source_write(self):
        original=hashlib.sha256(self.source.read_bytes()).hexdigest()
        receipts=[]
        for opts in (("--max-steps","1"),(),()):
            r=self.cmd(*opts)
            self.assertEqual(r.returncode,0,r.stderr)
            receipts.append(json.loads(r.stdout))
        self.assertEqual([(x["status"],x["executed"],x["provider_calls"]) for x in receipts],
                         [("paused",1,0),("complete",1,0),("complete",0,0)])
        self.assertEqual(receipts[1]["results"],receipts[2]["results"])
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(),original)
        self.assertNotIn("synthetic lesson",str(receipts))

    def test_missing_source_does_not_create_files(self):
        absent=self.root/"missing"
        r=self.cmd(source=absent)
        self.assertEqual(r.returncode,2)
        self.assertFalse(absent.exists())
        self.assertFalse(self.journal.exists())

    def test_same_file_source_and_journal_rejected(self):
        original=self.source.read_bytes()
        r=self.cmd(journal=self.source)
        self.assertEqual(r.returncode,2)
        self.assertEqual(self.source.read_bytes(),original)

    def test_unknown_agent_creates_no_job(self):
        with sqlite3.connect(self.source) as db:
            db.execute("PRAGMA foreign_keys=OFF")
            db.execute("DELETE FROM colony_agents")
        r=self.cmd()
        self.assertEqual(r.returncode,2)
        self.assertFalse(self.journal.exists())

    def test_multiple_explicit_agents_share_resumable_plan_without_crossed_records(self):
        colony=AgentColony(self.source)
        second=colony.spawn(self.agent,"reviewer","fixture",approved=True)
        third=colony.spawn(self.agent,"unselected","fixture",approved=True)
        for who in (second,third):
            colony.feedback(who,"task","lesson","fixture evidence")
            colony.feedback(who,"approved","accepted","fixture evidence",accepted=True)
        expected=[(who,action,[r["id"] for r in reader(who)]) for who in (self.agent,second)
                  for action,reader in (("pending",colony.list_pending_feedback),("accepted",colony.list_accepted_feedback))]
        before=self.source.read_bytes()
        first=self.cmd("--agent",second,"--max-steps","3")
        self.assertEqual(first.returncode,0,first.stderr)
        a=json.loads(first.stdout)
        self.assertEqual((a["status"],a["executed"]),("paused",3))
        wrong=self.cmd("--agent",third)
        self.assertEqual(wrong.returncode,2,wrong.stderr)
        self.assertFalse(wrong.stdout)
        second_run=self.cmd("--agent",second)
        self.assertEqual(second_run.returncode,0,second_run.stderr)
        b=json.loads(second_run.stdout)
        self.assertEqual((b["status"],b["executed"],b["provider_calls"]),("complete",1,0))
        self.assertEqual([(r["agent_id"],r["action"],r["ids"]) for r in b["results"]],expected)
        self.assertEqual(b["results"][:3],a["results"])
        self.assertEqual(json.loads(self.cmd("--agent",second).stdout)["executed"],0)
        self.assertEqual(self.source.read_bytes(),before)

    def test_duplicate_or_unknown_agent_in_group_is_rejected_before_journal_creation(self):
        for ident in (self.agent,"does-not-exist"):
            with self.subTest(ident=ident):
                r=self.cmd("--agent",ident)
                self.assertEqual(r.returncode,2,r.stderr)
                self.assertFalse(r.stdout)
                self.assertFalse(self.journal.exists())
