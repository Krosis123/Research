"""Measure clean evolution writers against the same coherent reference."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from atlantis.bnet import load_bnet
from atlantis.quantum.bnet_engine import _device
from atlantis.quantum.coherent_evolution import compile_evolution
from atlantis.quantum.cone_checkpoint import cone_checkpoint
from tools.benchmark_coherent_evolution import fixture
from tools.benchmark_final_quantum import exact_support


def model(args):
    if args.model_name == "yeast":
        args.model = None
        return fixture(args)[0]
    # A fully specified synthetic panel with three independently recurrent
    # five-node blocks, evaluated with all fifteen input rails by default.
    with TemporaryDirectory() as directory:
        lines = ["targets,factors"]
        for j in range(15):
            start = j//5*5
            a, b, c = (start+(j+offset)%5 for offset in (1, 2, 3))
            lines.append(f"x{j},x{a} ^ (x{b} & !x{c})")
        path = Path(directory)/"modular.bnet"
        path.write_text("\n".join(lines), encoding="utf-8")
        return load_bnet(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model_name", choices=("yeast", "modular"))
    parser.add_argument("method", choices=("shared", "checkpoint", "history", "cone"))
    parser.add_argument("output", type=Path)
    parser.add_argument("--horizon", type=int, default=16)
    parser.add_argument("--max-wires", type=int, default=256)
    parser.add_argument("--target")
    parser.add_argument("--trim", action="store_true")
    parser.add_argument("--factor-idle", action="store_true")
    args = parser.parse_args()
    began = perf_counter()
    network = model(args)
    before = _device()
    row = dict(model=args.model_name, source=network.metadata, method=args.method,
               horizon=args.horizon, target=args.target, wire_budget=args.max_wires,
               trim=args.trim, factor_idle=args.factor_idle, baseline_device=before)
    try:
        readouts = (args.target,) if args.target else None
        tick = perf_counter()
        if args.method == "cone":
            evolution, profile = cone_checkpoint(network, args.horizon, readouts=readouts,
                                                  trim_initial=args.trim, max_wires=args.max_wires)
        else:
            evolution = compile_evolution(network, args.horizon, method=args.method, readouts=readouts,
                                           trim_initial=args.trim, max_wires=args.max_wires)
            profile = {}
        row.update(profile, synthesis_seconds=perf_counter()-tick, status="compiled",
                   input_genes=evolution.input_genes, output_genes=evolution.genes,
                   wires=evolution.circuit.num_qubits, scratch=evolution.scratch,
                   native_gates=evolution.circuit.size(), native_depth=evolution.circuit.depth())
        if not before:
            raise RuntimeError("RTX device telemetry unavailable")
        budget = min(4096, before["free_mib"])
        row.update(exact_support(args, network, evolution, budget), status="verified_gpu")
    except (ValueError, RuntimeError) as error:
        row.update(status="rejected_or_failed", reason=f"{type(error).__name__}: {error}")
    row.update(wall_seconds=perf_counter()-began, final_device=_device())
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(row, out, indent=2)
        out.write("\n")


if __name__ == "__main__":
    main()
