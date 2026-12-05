# Second-machine reproduction

An independent machine has not yet reproduced the reported GPU timings. The recorded host is an RTX 4060 Laptop GPU on WSL2, with 8,188 MiB total device memory and NVIDIA driver 616.56. Its 4,096 MiB job budget applies to every GPU lane. Time-to-witness, first-pass, protocol and whole-process clocks must remain separate. Keep GPU jobs sequential and retain any rejected job or timeout in the report.

## Offline document and proof checks

1. Extract the ZIP to a fresh directory. Verify the sibling ZIP SHA-256, then verify every entry against SHA256SUMS. On a system with GNU Coreutils run `sha256sum -c SHA256SUMS` from the extracted root. On Windows run python publication/benchmarking/package.py verify path-to-review.zip.
2. Install Windows CPython 3.12.10 or record the substitute. Put Graphviz executables on PATH. Create an isolated environment, install the pinned integrated dependencies and Z3 5.4.1.0, and record `pip freeze --all`. Run the suite from ATLANTIS_Python with Qt offscreen. Keep a disposable extraction for GUI tests because one test writes a screenshot.
3. Verify every saved witness and proof without invoking a solver. From ATLANTIS_Python set PYTHONPATH=. and run:

       python tools/verify_phase11a.py docs/PHASE11A_PANEL.json docs/PHASE11A_CLASSICAL.jsonl
       python tools/audit_research_evidence.py --output local-audit.json --raw-phase9c ../raw/phase9c
       python -m pytest -q

4. From the archive root run `python publication/benchmarking/build.py local-build` with Matplotlib and Tectonic on PATH. The review build used Matplotlib 3.11.2. Compare generated tables, raw-record selectors and figure markings with the package. TeX and plotting library differences can affect rendering or PDF hashes. The exact-outcome counts and numerical values should agree.
5. To re-execute classical arms, run `python tools/run_phase11a.py docs/PHASE11A_PANEL.json classical phase11a-local.jsonl` from ATLANTIS_Python, still in the isolated environment. Recheck the new residual proofs and compare exact cycle identities and guard status. A timeout is an observed outcome and should be labeled accordingly.

## GPU lanes

Use the documented WSL2 CPython 3.14.4 environment or independently confirm compatibility. Keep Aer GPU and cuTensorNet installations separate. The pinned [environment guide](../../ATLANTIS_Python/docs/EXTERNAL_REVIEW.md) records wheels and Windows setup. Record CPU, GPU, RAM, OS, driver, CUDA libraries, Python, simulator versions and current device memory. Use the existing project lock files. Example commands from ATLANTIS_Python with the Aer GPU environment active:

~~~bash
export PYTHONPATH=. OPENBLAS_NUM_THREADS=2 CUDA_VISIBLE_DEVICES=0
timeout 90s python tools/validate_aer_gpu.py parity-local.json
python tools/run_phase11a.py docs/PHASE11A_PANEL.json gpu circuit-local.jsonl
timeout 60s python tools/phase11a_qiga.py docs/PHASE11A_PANEL.json dense-elimination-1-p1
~~~

Phase 11A imposes a 120-second deadline per case and a smaller simulation gate/width envelope. A valid GPU artifact records actual GPU and cuStateVec metadata, plus phase agreement, negligible ancilla leakage and independently checked probabilities. Missing GPU metadata means the GPU acceptance criterion remains unmet. A sample matrix or alternate CPU run can still verify semantics on compatible cases.

## Historical model and timing lanes

Use the pinned model manifest and check all downloads against raw-byte SHA-256. Downloaded external models remain with their original rights holders. Copy the regressions into scratch before writing re-run reports. Do not substitute another model or sample law under a shared name.

~~~bash
python tools/fetch_review_models.py external-models
python tools/replicate_review_benchmarks.py review-cold-local.jsonl --model external-models/cancer183.bnet
timeout 285s python tools/benchmark_rare_basin_search.py aer sink7 rare-sink7-local.json
timeout 285s python tools/validate_multivalued_bnet.py external-models/big_model.bnet \
  docs/EPIDERMIS2D_THRESHOLD_INPUTS.json --previous docs/PHASE8_REPRODUCIBILITY.json \
  --gpu --output phase8d-local.json
~~~

Use the actual downloaded names printed by the manifest tool. Raw files freeze the starts, labels, inputs and accepted outcomes. The matched cold driver uses ten fresh workers per arm with one worker at a time and an outer per-worker timeout. The timing host and environment remain shared within that design. Review the [historical guide](../../ATLANTIS_Python/docs/REPRODUCIBILITY_GUIDE.md) for the rest of the panel, original tensor environment and archived biological subsets.

A reviewer report should give the package checksum, input fingerprints, command, elapsed timers, hardware metadata, test and proof counts, discrepancies and skipped cases. Report replication of exact outputs and runtime conclusions separately. Do not pool measurements across machines without an explicit comparison design.
