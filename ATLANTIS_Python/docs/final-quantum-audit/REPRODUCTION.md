# Final same-machine reproduction

The baseline replays started from a Git archive of `2462ba3`, extracted to a fresh working directory. They used new Python 3.14.4 virtual environments populated by copying the installed dependency sets from the previous isolated environments. Each replay ran in a fresh process with a cleared environment and a fixed GPU identifier. This reproduces the software on the same RTX 4060 Laptop GPU and driver 616.56. The package trees were copied from already installed builds. The phase establishes same-machine reproducibility. [Aer package lock](results/aer-lock.txt) · [Tensor package lock](results/tensor-lock.txt)

| Replay | Result on the fresh checkout |
|---|---|
| Synthetic 1,000-node trajectory | 1,000 GPU rule outputs per update with zero fallback. 14 updates and a verified period-two cycle. 5,600 GPU submissions, 9 wires maximum and 17.28 s wall time. |
| Multicellular RA, 1,076 Boolean components | 853 dynamic rules and 223 fixed inputs. Seed 11808 reproduced all 159 updates and the archived period-130 cycle at transient 29. Four independently bounded chunks used 30,210 submissions in 132.36 s total. |
| iMC1010v1, 572 identified genes | 583 rule rows and 572 unique RefSeq protein-coding genes. Aerobic glucose seed 2501 reached the archived fixed point in five updates, comparing 2,915 workbook outputs. |
| Published regulatory extension, 924 genes | The 935-rule activity vector matched the earlier vector. Independent and published-overlap mismatch counts were both zero. |
| SBF 256-round search | Aer-native two-update circuit with 7 independent input wires and 12 total wires. Full-vector parity and the small overshot marked probability reproduced. |
| 20-input amplitude estimation | Six measured depths. 241 of 256 fit trials met the joint criterion, with probability parity to `1.39e-14`. Each trial budgets 1,184 conceptual predicate calls, including 192 terminal flag evaluations. |
| 105-wire cuTensorNet trajectory | Sixteen-update conditional circuit reproduced the norm and eight selected complex amplitudes. |

[Raw replay records](results/reproduction.json) · [Pinned RA model fingerprints](../biological-gpu-scaling/provenance.json) · [Published regulatory inputs](../expanded-gene-gpu/README.md)

## Recreate the audited software and inputs

From the repository root on Windows, create a read-only archive of the original source using `git archive --format=tar --output=C:/Temp/atlantis-baseline.tar 2462ba3 ATLANTIS_Python`. In WSL2 create a fresh directory and extract that archive. Create two independent virtual environments with `python3 -m venv --without-pip`. Copy the matching `lib/python3.14/site-packages` directory contents from the previous isolated Aer and tensor environments. Compare `python -m pip list --format=freeze` to the two saved locks. Where exactly pinned wheels are available, an isolated install can also use those locks. The tensor and Aer GPU package sets are separate. For workbook verification use the existing isolated `xlrd==2.0.2` reader.

Download the RA export, iMC1010v1 workbook, iJR904 conditions, RefSeq file and published extension according to the recorded source instructions. For the workbook replay use the original aerobic condition generation and archived comparison checks. For the extension use the pinned aerobic boundary in the original record. The CLI checks model fingerprints wherever the source format supports a digest. [RA source setup](../biological-gpu-scaling/REPRODUCTION.md) · [572-gene source setup](../distinct-gene-gpu/REPRODUCTION.md) · [924-gene source setup](../expanded-gene-gpu/README.md)

## Run the seven baseline milestones

Run this from the extracted `ATLANTIS_Python` directory. Set `AER_PY`, `TENSOR_PY`, `RA_MODEL`, `WORKBOOK`, `WORKBOOK_PREPARED`, `XLS_READER`, and `EXTENSION_DATA` to the respective inputs. `WORKBOOK_PREPARED` and `EXTENSION_DATA` refer to the documented prepared output and pinned input directories above. `GENE_ANNOTATION` refers to the compressed MG1655 RefSeq feature table.

```bash
export PYTHONPATH=. OPENBLAS_NUM_THREADS=2 CUDA_VISIBLE_DEVICES=0 PYTHONDONTWRITEBYTECODE=1
out=$(mktemp -d)

timeout -k 5 125 "$AER_PY" -m tools.benchmark_direct_scaling "$out/synthetic1000.json" --size 1000
for chunk in 1 2 3 4; do
    timeout -k 5 190 "$AER_PY" -m tools.resume_direct_gpu "$RA_MODEL" "$out/ra.json" \
        --case-safe-symbols --seed 11808 --chunk 48 --target 256 --batch 128 --pack-width 12
done
PYTHONPATH=.:"$XLS_READER" timeout -k 5 115 "$AER_PY" -m tools.run_imc1010 \
    "$WORKBOOK" "$WORKBOOK_PREPARED" glucose-aerobic "$out/imc1010.json" --horizon 10 --chunk 10 --seed 2501
timeout -k 5 95 "$AER_PY" -m tools.run_regulatory_extension "$EXTENSION_DATA" "$EXTENSION_DATA/boundary.json" \
    --annotation "$GENE_ANNOTATION" --output "$out/extension.json"
timeout -k 5 95 "$AER_PY" -m tools.benchmark_coherent_evolution "$out/sbf256.json" \
    --horizon 2 --task grover --target SBF --compact --kickback --rounds 256 --aer-native --fusion
timeout -k 5 160 "$TENSOR_PY" -m tools.benchmark_scalable_intervention "$RA_MODEL" persistent20 \
    "$out/qae.json" --mode estimate
timeout -k 5 100 "$TENSOR_PY" -m tools.benchmark_coherent_evolution "$out/coherent105.json" \
    --model "$RA_MODEL" --scope-strategy feedback --width 32 --boundary 16 --horizon 16 --backend tensor --repeats 1
```

## Run the new engineering checks

Run the following on the final source checkout, with the same pinned interpreters and model. The audit ran experiments sequentially. The runner records the selected backend, effective 4 GiB limit, admitted circuit, verification details and terminal outcome in JSON. On success compare recorded amplitudes, norms, orbit hashes and measurements before comparing runtime. The pilot tolerances were `1e-9` for complex-amplitude, probability and norm differences unless a test imposed a lower tolerance.

```bash
for horizon in 4 8 16; do
    timeout -k 5 90 "$TENSOR_PY" -m tools.benchmark_final_quantum sparse \
        "$out/yeast-$horizon.json" --horizon "$horizon"
done
for method in checkpoint history; do
    timeout -k 5 100 "$TENSOR_PY" -m tools.benchmark_final_quantum sparse \
        "$out/yeast-$method.json" --method "$method" --horizon 16
done
timeout -k 5 90 "$TENSOR_PY" -m tools.benchmark_final_quantum contraction "$out/plan-basis.json"
timeout -k 5 90 "$TENSOR_PY" -m tools.benchmark_final_quantum contraction "$out/plan-native.json" --native
timeout -k 5 95 "$TENSOR_PY" -m tools.benchmark_final_quantum contraction "$out/plan-sliced.json" \
    --native --slices 16 --path-samples 16
timeout -k 5 105 "$TENSOR_PY" -m tools.benchmark_final_quantum sparse "$out/wide-support.json" \
    --model "$RA_MODEL" --horizon 16 --factor-idle
timeout -k 5 110 "$TENSOR_PY" -m tools.benchmark_final_quantum observables "$out/wide-pauli.json" \
    --model "$RA_MODEL" --horizon 16
timeout -k 5 160 "$AER_PY" -m tools.benchmark_final_quantum adaptive "$out/adaptive.json" --trials 64
timeout -k 5 90 "$TENSOR_PY" -m tools.benchmark_coherent_evolution "$out/mps24.json" \
    --model "$RA_MODEL" --width 12 --boundary 2 --horizon 2 --backend mps
```

Each new optimized experiment records `status` and a reason when rejected. Planner FLOP numbers depend on the chosen path, and the stored cold/warm timings include session-specific initialization and caching. The final unit and regression check used Windows with `PYTHONPATH=.`, `QT_QPA_PLATFORM=offscreen` and the repository’s Graphviz binary directory on `PATH`. It passed 382 tests.
