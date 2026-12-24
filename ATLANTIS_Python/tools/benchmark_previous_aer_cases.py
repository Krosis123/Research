"""Compare the previous exact Aer GPU implementation with matched analysis clocks."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter

from atlantis.basin_trajectories import archived_cycle_details
from atlantis.bnet_archive import load_archive
from atlantis.quantum.bnet_engine import ExecutionLimit, _device, _local_plan, _prepare_hybrid
from tools.benchmark_native_cases import encode_cycles, summarize


def bench(manifest, starts, seconds):
    begun = perf_counter()
    data, network, initial, fate, _ = load_archive(manifest,include_reference=False)
    if not 1 <= starts <= len(initial):
        raise ValueError("Invalid archived cohort length")
    initial = initial[:starts]
    device = _device()
    if not device:
        raise RuntimeError("NVIDIA telemetry unavailable")
    local = _local_plan(network)
    if local[2]:
        raise RuntimeError("Aer comparison requires strict quantum execution")
    deadline = begun+seconds

    def wait():
        time_left = deadline-perf_counter()
        if time_left<=0:
            raise ExecutionLimit("Previous Aer run reached its deadline")
        return time_left

    stats = dict(circuits=0,budget=50000,gpu_seconds=0.,max_output_probability_error=0.)
    evaluate = _prepare_hybrid(network,local,"direct",min(4096,device["free_mib"]),lambda x:x,wait,stats,
                               direct_batch_size=128,pack_width=12,packed_keys=True)
    started = perf_counter()
    traced = archived_cycle_details(network,initial,data["horizon"],evaluate,(ExecutionLimit,))
    row = summarize(network, fate, traced)
    ended = perf_counter()
    reference = archived_cycle_details(network,initial,data["horizon"],network.step,())
    matches = traced[:3]==reference[:3] if row["status"]=="complete" else None
    if matches is False:
        raise RuntimeError("Previous Aer trajectory disagrees with the independent replay")
    verify = perf_counter()-ended
    encode_cycles(row)
    row.update(temperature="cold",analysis_seconds=ended-started,reference_agreement=matches,**stats)
    return dict(case=data["case"],condition=data["condition"],condition_index=data["condition_index"],
                replicate=data["replicate"],starts=starts,initial_sha256=sha256(initial.tobytes()).hexdigest(),
                backend="Aer GPU cuStateVec",policy="Aer packed",timing_protocol="analysis-v2",
                end_to_end_cold_seconds=ended-begun, independent_replay_seconds=verify,
                calibration_seconds=0., gpu_rules=len(stats["gpu_rules"]), groups=len(local[1]),
                packed_groups=None, first_tick_instances=None, peak_width=stats.get("max_submitted_wires"),
                gates=stats["compiled_gates"], depth=stats["compiled_max_depth"],
                pool_reserved_bytes=None, passes=[row],cpu_fallback=0,transition_tables=False)


if __name__=="__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("manifest",type=Path)
    cli.add_argument("output",type=Path)
    cli.add_argument("--starts",type=int,default=4)
    cli.add_argument("--seconds",type=int,default=110,choices=range(1,246),metavar="1–245")
    args = cli.parse_args()
    result = bench(args.manifest,args.starts,args.seconds)
    args.output.write_text(json.dumps(result,separators=(",",":"))+"\n",encoding="utf-8")
