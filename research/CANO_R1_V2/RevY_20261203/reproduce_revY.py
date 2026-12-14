#!/usr/bin/env python3
"""Run the CAD model into a new temp dir; original SHA manifest unchanged."""
import hashlib,json,tempfile
from pathlib import Path
import cadquery as cq
from revY_dual_support import ROOT,build

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def run():
    reference=ROOT/'output/REV_Y_DUAL625_LOAD_GATE.json'
    with tempfile.TemporaryDirectory(prefix='revY_replay_') as d:
        x=build(Path(d))
        replay=Path(d)/reference.name
        if sha(replay)!=sha(reference):raise RuntimeError('Different JSON bytes on new replay')
        files=sorted(Path(d).glob('*.step'))
        if len(files)!=15:raise RuntimeError(f'STEP count mismatch {len(files)}')
        for step in files:
            p=cq.importers.importStep(str(step))
            if len(p.solids().vals())!=1 or p.val().Volume()<=0:
                raise RuntimeError('Invalid CAD on replay: '+step.name)
        print(json.dumps({'repeat_output_sha256':sha(replay),'step_solids_reimported':len(files),
                'physical_release':x['physical_robot_release'],'replay':'PASS'},indent=2))
if __name__=='__main__':run()