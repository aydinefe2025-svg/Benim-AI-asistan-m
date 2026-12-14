# Rev C geometry required — binary not in Git

This directory must contain `R1_V2_M2_BOLT_CORRECTED_45PART_DEMO.glb` from the verified CANO Rev L downloadable ZIP / original Rev C archive.

SHA-256: `d0eb9c255882fe97af54f26f7ee1332b4c80236e55fa7cf685ef0e7d0cbb0b1d`

The 45-part GLB is kept in the evidence ZIP, **not committed to the main CANO app repository**. Tests fail closed if it is absent or differs. This draft branch is a computational research proposal, not a motor controller, manufacturing approval or robot safety certification.

Reproduce with `python -m unittest test_revL test_cad test_layout -v` after putting the source file at this path and installing `numpy trimesh cadquery`.
