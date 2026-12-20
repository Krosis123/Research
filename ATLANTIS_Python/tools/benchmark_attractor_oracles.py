"""GPU first-witness probes for the same exact periods in the classical panel."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import numpy as np

from attractor_benchmark_panel import DOCS, cases, feedback_plan, source
from benchmark_attractor_solvers import replay
from benchmark_bnet_competitive import Monitor
from benchmark_general_period import circuits, dense_backend, probabilities
from atlantis.quantum.ross.grouped import amplify
from phase11a_reference import BinaryTable


def run(case, args):
    with TemporaryDirectory() as tmp:
        network, digest = source(case, args.bbm, Path(tmp))
    fixed = {network.index(name): bit for name, bit in network.clamped.items()}
    began = perf_counter()
    plan = feedback_plan(network, fixed)[0]
    prep = perf_counter()-began
    builder, verify, shape = circuits(network, plan, args.period, args.oracle)
    if builder is None:
        raise ValueError(shape.get("reason", "Reversible resource preflight rejected this case"))
    oracle = builder()
    width = shape["search_wires"]
    if width > 16 or oracle.num_qubits > 22:
        raise ValueError(f"Pilot admission cap: {width} search and {oracle.num_qubits} total wires")
    build_s = perf_counter()-began
    with Monitor(True) as monitor:
        state, profile = probabilities(dense_backend(), amplify(oracle, width, 1), width)
    setup_s = perf_counter()-began
    rng = np.random.default_rng(args.seed)
    first = None
    witness = None
    tick = perf_counter()
    for proposal in range(1, 17):
        label = int(rng.choice(1 << width, p=state/state.sum()))
        hit, _ = verify(label)
        if hit is not None:
            # Existing oracle verifies its Boolean lift, then an independent
            # original-rule replay checks the complete witness again.
            witness = tuple(tuple(row) for row in hit[0])
            replay(network, fixed, witness, args.period)
            first = proposal
            break
    verify_s = perf_counter()-tick
    if network.n-len(fixed) <= 16:
        truth = set(BinaryTable.build(network, fixed).exact_period(args.period).values())
        if witness is not None and witness not in truth:
            raise AssertionError("Quantum proposal is absent from the exhaustive reference")
    return dict(status="witness_verified" if witness else "proposal_budget_exhausted",
                case=case[0], period=args.period, oracle=args.oracle, seed=args.seed,
                fingerprint=digest, fixed_inputs=network.clamped, witness=witness,
                search_wires=width, circuit_wires=oracle.num_qubits, gpu_circuits=1,
                executed_grover_rounds=1, conceptual_oracle_calls=first or 16,
                first_proposal=first, feedback_preprocessing_s=prep, synthesis_s=build_s-prep,
                cold_setup_s=setup_s, sampling_and_verification_s=verify_s,
                cold_method_s=setup_s+verify_s, **profile, **monitor.report())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case")
    parser.add_argument("period", type=int, choices=(1, 2, 3))
    parser.add_argument("oracle", choices=("trace", "adaptive"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--bbm", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=17)
    args = parser.parse_args()
    registry = json.loads((DOCS/"registry.json").read_bytes())
    all_cases = {case[0]: case for stage in ("pilot", "expansion") for case in cases(registry, stage)}
    with args.output.open("x", encoding="utf-8") as out:
        try:
            record = run(all_cases[args.case], args)
        except (TimeoutError, ValueError, RuntimeError) as error:
            record = dict(case=args.case, period=args.period, oracle=args.oracle, seed=args.seed,
                          status="rejected_or_failed", reason=f"{type(error).__name__}: {error}")
        json.dump(record, out, separators=(",", ":"))
        out.write("\n")


if __name__ == "__main__":
    main()
