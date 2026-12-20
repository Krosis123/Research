# Phase 8A | BNET reproducibility audit

## Finding

Both historical 760-variable fixed points are valid. The desktop and historical runs sampled different initial-state laws. Their compiler fallback counts also differ because the symbolic product budget changed from a per-multiplication check to a per-rule cumulative check. The matched replays found no trajectory mismatch attributable to compiler fallback.

The byte-identical model files `big_model.bnet` and `model3.bnet.txt` have SHA-256 `9daed797b2040d48640a3e0985c3bbdba5ce610d2e3287039a47baa1eef79323`. The earlier native Aer record carries the same fingerprint. Both configurations have 695 regulated Boolean variables and 65 unregulated inputs fixed at zero. States compared by exact variable name because the historical importer sorts external inputs while the integrated importer keeps first reference order. All trajectories use synchronous update and a 256-step horizon in the audit.

| Run or replay | Initial-state law | Discovery |
|---|---|---|
| Historical native tables, seed 42 | Explicit all-zero start followed by seven draws over threshold-group levels | All-zero fixed point once. A distinct fixed point with 24 active bits seven times. |
| Integrated desktop reproduction, seed 40 | Independent fair Boolean bits conditional on fixed inputs | The 24-active-bit fixed point on all 100 discovery starts and all 3,000 fresh audit draws. |
| Integrated Boolean replay, seed 42 | Independent fair Boolean bits conditional on fixed inputs | Same 100 / 3,000 result, with zero unresolved. |
| Threshold replay, seed 40 | Uniform levels within each of 190 threshold groups | All 100 discovery starts reached the 24-active-bit point. Fresh audit had 2,931 visits to it, one to the all-zero point and 68 visits to other attractors. |
| Threshold replay, seed 42 | Same threshold law | Discovery reached the 24-active-bit point 99 times and another attractor once. Audit had 2,927 visits to the 24-active-bit point and 73 to other attractors. |

The historical fixed-point candidates pass every equation in the original BNET evaluator and the integrated evaluator, including all external clamps. Both satisfy the inferred ordered threshold encoding. The 100 unrestricted discovery starts at each seed violated at least one threshold group, even though their final fixed point was valid. Thus the observed difference follows from the deliberate zero start and sampling law, with seed affecting which low-frequency basins were visited. The threshold replay also verified two additional distinct fixed points. At seed 40, there were 69 draws outside the frozen discovery set, giving a 97.19698% lower bound. At seed 42, discovery included one of the two additional points and the audit had 24 misses, giving a 98.87675% lower bound. The unrestricted audit bounds the unseen basin mass under its own Boolean law and horizon.

The same desktop GPU configuration reproduced 688 GPU rules, seven CPU rules, 373 circuits and the reported coverage to displayed precision. The earlier grouped plan produced 692 GPU rules and three CPU rules. The four additional rules are `v_v102_Ligand_in_b2`, `v_v169_Ligand_in_b2`, `v_v170_Ligand_in_b2` and `v_v272_Ligand_in_b2`. Each exceeded the new cumulative cap of 150,000 symbolic products. The compiler routes them explicitly to original-rule evaluation. The older compiler used that limit separately for each multiplication. Both also cap intermediate terms and local support.

## Coverage and independence

The engine creates separate NumPy SeedSequence children with spawn keys 0 and 1 for discovery and audit. It verifies and freezes the discovery cycle set before the audit samples any starts. The audit uses 128-row independent batches and scores every unresolved path and every cycle outside the frozen set as a failure. The resulting one-sided exact binomial lower bound at zero failures in 3,000 is `0.05**(1/3000) = 0.999001920988003` at 95% confidence. The test suite explicitly exercises unknown, unresolved and unsampled cases. The assurance requires the stated i.i.d. draw law, input context and horizon. It measures mass, and the two models' quoted confidence levels are per-model.

The 183-variable desktop case was also reproduced from SHA-256 `525f0d1d5429ef0a7eafc2d56705e90bb7d2d9434fddca8bda772d245312fa58`. All 100 starts reached its period-20 cycle. The GPU run produced 72 circuits for 183 rules with no CPU fallback, took 3.568 seconds, and again returned a 99.900192% lower bound from 3,000 fresh audit draws. The same CLI run uses `--mode tables --starts 100 --audit-samples 3000 --seed 40` with the 183-variable BNET and default horizon and memory. [183-variable GPU reproduction](PHASE8_CANCER_DESKTOP.json)

## Reproduce

From `ATLANTIS_Python` in WSL, set `PYTHONPATH=.` and `OPENBLAS_NUM_THREADS=1`. Run with the existing Aer GPU environment and the original standalone artifacts from the earlier out-of-sample experiments.

```bash
timeout 285s ~/.venvs/atlantis-gpu-phase2a/bin/python tools/audit_bnet_reproducibility.py \
  /mnt/c/Users/usman/Downloads/big_model.bnet \
  /mnt/c/Users/usman/Downloads/epidermis_2d_zero_inputs.json \
  /mnt/c/Users/usman/Downloads/atlantis-unseen-gpu \
  --gpu --output reproducibility.json
```

Remove `--gpu` for classical replay alone. The artifact directory supplies the earlier parser, compiler and saved candidate states. The committed [audit record](PHASE8_REPRODUCIBILITY.json) contains both fixed-point bitstrings, their bit order, cohort counts and the actual desktop-equivalent GPU outcome.
