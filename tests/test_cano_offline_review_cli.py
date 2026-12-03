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
