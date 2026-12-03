# J0740 full-domain frozen native snapshot and first half-step evidence (2026-12-03)

Scope: independent CPU C++ replay of exact accepted #1223 snapshot, not a new native Cactus evolution. Snapshot SHA256 dc1825cf775baaaf6e889d78600ca46ed23ea25fa379f88d9bc578bf015575d6; EOS SHA256 8eae30bda179579b8ca2f1a2a97ba034d1583de1485193d40f2eb83ca7503d91.

* Full initial RHS: 262144 cells, 798720 unique faces, 4392 interfaces, zero errors. Exterior analytic cold-atmosphere specialization, verified ghost condition; physical boundary flux is a modeled cold flux, not native CarpetX flux capture. Independent budget residual max 1.4190304092073049e-19; single unpaired face negative control 6.435321794413014e-16.
* Frozen metric half-step dt=0.09375: original energy-only red 117 subcold failures. Entropy recovery 117/117; 109 retain matter, 8 return to existing physical density atmosphere threshold. All 262144 recovery/projection ledger classifications verified; 258925 atmosphere, 3110 energy, 109 entropy. No changed acceptance thresholds.
* Entropy-recovered profile 109/109; D-normalized moment mismatch 9.4961715167246657e-15, entropy integral mismatch 5.2648026707010477e-12; 2616 equal-state flux samples; other six flux components unchanged; four negative tests rejected.
* Archive J0740_full_domain_first_stage_20261203.tar.gz, SHA256 0860bec8a7980e3081817514dbdcc2b67c3ff825b4a863e7ee8791ed1ca23699, 48 verified payload files, independent archive readback exact. Raw private inputs not published.

The two headers in this branch are locally tested candidates only. The existing native installer/evolution guard is unchanged. Dynamic boundary/atmosphere, full next-stage mixed entropy-mode RHS, coupled metric and Tmunu, native RK stages, dynamical convergence and 9/9 acceptance remain open. Do not merge or label the whole research complete.
