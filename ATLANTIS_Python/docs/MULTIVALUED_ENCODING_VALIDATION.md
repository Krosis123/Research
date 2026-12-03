# Phase 8D | Multivalued encoding validation

## Authoritative encoding

The 760-bit BBM 252 export corresponds to the BioModelAnalyzer model Skin2D_5X2. The pinned original XML and the catalog's source BMA JSON agree on every ID and range for all 198 components. Eight have range 0–0 and no exported threshold bits. The remaining 190 have range 0–4. Every exported threshold bit maps to a source component ID, and every source range is covered exactly. The range metadata and source IDs establish the mapping. Exported bit names are used to locate the checked thresholds. [Original BMA model](https://github.com/hallba/BioModelAnalyzer/blob/edd152d899e850a23402b888472dc52f562040fc/Models/xmlForBMA/Skin2D_5X2.xml) · [Pinned catalog source](https://github.com/sybila/biodivine-boolean-models/blob/314b2fed94689c38d3aaaf8101ed622b3501c7f7/sources/252_MAMMALIAN-EPIDERMIS-2D/source.raw.bma.json) · [BMA conversion API](https://docs.rs/biodivine-lib-io-bma/latest/biodivine_lib_io_bma/struct.BmaModel.html)

[The verified manifest](EPIDERMIS2D_THRESHOLD_INPUTS.json) records both source fingerprints, the exact BNET SHA-256, and ordered bit groups. It conditions the 65 independent input bits at zero for this experiment. For level `k` in the Van Ham encoding, bits 1 through `k` are one and the rest are zero. Explicit fixed bits constrain each level to an interval. ATLANTIS rejects inconsistent clamps and samples uniformly from each admissible interval. Independent component draws are uniform over the Cartesian product of encoded states under those clamps. The engine checks the starting state and every observed successor, and validates the exported attractor encodings. The regulatory expressions and synchronous BNET update semantics are preserved. The experiment evaluates this encoding and update convention. Other source-model update schedules remain outside its scope.

Use **threshold** to require declared ordered groups and sample biological levels, or **boolean** to sample individual bits without encoding restrictions. **uniform** retains its existing behavior of selecting the declared encoding if present. The run records the law and source provenance. The desktop detects missing update rules through **Configure external inputs**, requires explicit bit values, exposes starts, audit samples, confidence and the reversible compiler, and reports the number of threshold groups in the selected configuration. Results report per-start transient lengths and minimum, mean and maximum over resolved starts. The CPU fallback checkbox keeps its explicit consent requirement.

## Reproduced and expanded 760-bit discovery

The historical seed-40 threshold cohort was replayed in its original draw ordering using the source-verified group membership. Only one fixed point was in the original discovery set. The 69 previously unknown audit visits reached three additional fixed points. Each passed exact replay of all original regulatory equations and the encoding constraints.

| Fixed-point class | Historical audit visits |
|---|---:|
| Originally discovered 24-active-bit fixed point | 2,931 |
| Additional fixed point | 52 |
| Additional fixed point | 16 |
| All-zero fixed point | 1 |

The earlier audit cohort was then treated as discovery evidence. A separate 100-start threshold GPU run at seed 84033 used 494 circuits on the RTX 4060, evaluated all 695 regulated rules with zero classical fallback, and resolved all trajectories in 4.130 s. It reached two of the four fixed points, on 98 and two starts respectively. All four verified identities were frozen before certification.

The new audit used seed 84002 and **3,000 fresh threshold-valid starts**. Every start reached a frozen fixed point within 256 synchronous updates. The **one-sided 95% lower bound was 99.900192%**. The certificate applies to the stated valid-level law and fixed input conditions. The matching numerical value in the earlier unrestricted Boolean run pertains to a different law. Unknown cycles and horizon-censored trajectories both count against coverage. Completeness of the full attractor set remains open. [Machine-readable replay and fresh certificate](PHASE8D_VALIDATION.json)

## Reproduce

From `ATLANTIS_Python` in WSL, set `PYTHONPATH=.` and `OPENBLAS_NUM_THREADS=1`. Use the original BNET export and the committed manifest.

```bash
timeout 285s ~/.venvs/atlantis-gpu-phase2a/bin/python tools/validate_multivalued_bnet.py \
  big_model.bnet docs/EPIDERMIS2D_THRESHOLD_INPUTS.json \
  --previous docs/PHASE8_REPRODUCIBILITY.json --gpu --output phase8d.json
```

To regenerate the manifest, download the two pinned source files linked above and pass them to `tools/make_bma_encoding.py` with the BNET and the explicit fixed input JSON. Use `--source` for the pinned BMA JSON URL, `--original-xml` and `--original-source` for the pinned original XML, and `--inputs` for the assignments. The tool checks IDs and inclusive level ranges before emitting the model-bound configuration.
