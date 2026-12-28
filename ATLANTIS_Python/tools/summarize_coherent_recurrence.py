"""Flatten isolated worker records and plot the executed sparse resource panel."""
import argparse
import csv
import json
from pathlib import Path
import re


def read_worker(path):
    records = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.startswith("{")]
    row = records[0] | records[-1]
    planned = next((item["probe_plan"] for item in records if "probe_plan" in item), {})
    log = path.with_suffix(".err")
    code_file = path.with_suffix(".exit")
    code = int(code_file.read_text()) if code_file.exists() else None
    result = row.get("result")
    if result is None:
        message = "External worker exceeded its wall-clock limit before returning a terminal shot"
        if code != 124:
            errors = log.read_text() if log.exists() else ""
            root = re.search(r"(?:cuTensorNetError|RuntimeError): ([^\n]+)", errors)
            message = root.group(1) if root else f"Worker exited with code {code} without a result"
        result = dict(status="timeout" if code == 124 else "execution_failed", resource_limitation=message)
    stats = result.get("simulation", ())
    witnesses = result.get("witnesses", [result] if "attractor" in result else [])
    counts = result.get("attempts", ())
    settings = row["settings"]
    quantum = row["method"] not in ("classical", "reference", "sat")
    profile = result.get("largest_attempt", planned.get("circuit", {}))
    reason = result.get("resource_limitation")
    if result.get("underlying_resource_error") and result["underlying_resource_error"] != reason:
        reason = f"{reason} / {result['underlying_resource_error']}"
    return {
        **{key: row[key] for key in ("id", "model", "model_sha256", "config_sha256", "method", "host",
                                     "total_variables", "fixed_inputs", "dynamic_variables", "varying_initial_bits",
                                      "independent_initial_coordinates", "initial_domain_size")},
        "distribution": "uniform cohort indices" if settings.get("sample_size") else row["distribution"],
        "initialization_domain": "sampled cohort" if settings.get("sample_size") else "full declared domain",
        "amplification_evidence": ("nonzero rounds executed" if result.get("phase_oracle_calls", 0)
                                   else "zero-round coherent witness circuit" if quantum and
                                   (result.get("actual_attempts") or counts) else None),
        "backend": result.get("backend") or ("cuTensorNet MPS" if row["method"] == "mps-probe"
                                            else "cuTensorNet exact contraction" if row["method"] == "tensor-probe"
                                            else row["requested_backend"] if quantum else "CPU Z3 SAT" if row["method"] == "sat" else "CPU NumPy"),
        "horizon": settings["horizon"], "seed": settings["seed"], "target_attractors": settings["targets"],
        "requested_period": settings.get("period"), "fixed_rounds": result.get("fixed_rounds"),
        "successful_shots": result.get("successful_shots"), "hit_fraction": result.get("hit_fraction"),
        "reference_orbits": result.get("orbit_identities"),
        "theoretical_round_probabilities": json.dumps(result.get("theoretical_round_probabilities", {})),
        "classical_gate_propagations": result.get("classical_gate_propagations"),
        "excluded_after": result.get("exclusion_prefix_id"), "exclusion_prefix": result.get("exclusion_prefix"),
        "sat_checks": result.get("sat_checks"),
        "attempt_budget": settings["attempts"], "oracle_budget": settings["oracle_budget"],
        "memory_budget_mib": settings["memory_mib"] if quantum else None,
        "biological_binary_space_size": str(1 << row["total_variables"]),
        "cohort_size": result.get("cohort_size", settings.get("sample_size")),
        "cohort_seed": result.get("cohort_seed", settings.get("cohort_seed")),
        "cohort_sha256": result.get("cohort_sha256"),
        "cohort_generator": result.get("cohort_generator", settings.get("cohort_generator")),
        "affine_rank": result.get("affine_rank"),
        "distinct_configurations": result.get("distinct_configurations"),
        "duplicate_configurations": result.get("duplicate_configurations"),
        "affine_parameter_bytes": result.get("affine_parameter_bytes"),
        "host_cohort_bytes": result.get("host_cohort_bytes"),
        "index_wires": result.get("search_bits") if settings.get("sample_size") else None,
        "forward_load_calls": result.get("forward_load_calls"), "inverse_load_calls": result.get("inverse_load_calls"),
        "loader_elementary_gates": result.get("loader", {}).get("gates"),
        "loader_native_toffolis": result.get("loader", {}).get("toffolis"),
        "loader_elementary_depth_bound": result.get("loader", {}).get("depth"),
        "initial_preparation_elementary_gates": result.get("initial", {}).get("gates"),
        "max_elementary_depth_is_upper_bound": result.get("largest_attempt", {}).get("depth_is_upper_bound"),
        "measured_cohort_indices": json.dumps([item.get("cohort_index") for item in witnesses]),
        "full_history_state_wires_lower_bound": (settings["horizon"]+1)*row["dynamic_variables"] if quantum else None,
        "logical_qubits": result.get("logical_wires", planned.get("logical_wires")),
        "measurement_bits": result.get("terminal_measurement_bits", planned.get("terminal_measurement_bits")),
        "planned_attempt_gates": profile.get("gates"), "planned_attempt_depth": profile.get("depth"),
        "planned_attempt_toffolis": profile.get("toffolis"), "stop_reason": result.get("stop_reason"),
        "status": result["status"], "resource_limitation": reason,
        "completed_attempts": result.get("actual_attempts", len(counts)),
        "attempt_rounds": json.dumps([attempt["depth"] for attempt in counts]),
        "forward_queries": result.get("forward_transition_calls"), "inverse_queries": result.get("inverse_transition_calls"),
        "verification_queries": result.get("verification_steps"),
        "grover_iterations": result.get("phase_oracle_calls"), "recurrence_oracle_calls": result.get("phase_oracle_calls"),
        "classical_recurrence_checks": result.get("classical_recurrence_checks"),
        "elementary_gate_equivalent_total": result.get("elementary_gate_equivalent_total"),
        "native_toffoli_total": result.get("toffoli_total"), "max_executed_depth": result.get("max_executed_depth"),
        "peak_sparse_support": max((item.get("peak_live_entries", 0) for item in stats), default=0) or None,
        "sparse_support_visits": sum(item.get("support_visits", 0) for item in stats) or None,
        "simulator_array_bytes_bound": max((item.get("array_bytes_bound", 0) for item in stats), default=0) or None,
        "peak_final_mps_bond": max((max(item.get("mps_final_bonds") or [0]) for item in stats), default=0) or None,
        "gpu_pool_reserved_bytes": max((item.get("cupy_pool_reserved_bytes", 0) for item in stats), default=0) or None,
        "peak_process_bytes": row.get("peak_process_bytes"), "final_rss_bytes": row.get("rss_bytes"),
        "compilation_seconds": result.get("compilation_seconds", planned.get("compilation_seconds")),
        "simulation_seconds": result.get("simulation_seconds"), "classical_analysis_seconds": result.get("classical_analysis_seconds"),
        "verification_seconds": result.get("verification_seconds"), "worker_end_to_end_seconds": row.get("worker_seconds"),
        "worker_watchdog_seconds": 28 if row["id"].endswith("-probe-h2") else 24 if code is not None else None,
        "verified_witnesses": len(witnesses) if quantum else None, "classical_witnesses": len(witnesses) if not quantum else None,
        "periods": json.dumps([w["period"] for w in witnesses]),
        "cycles": json.dumps([["".join(map(str, phase)) for phase in w["attractor"]] for w in witnesses]),
        "measured_start_and_history": json.dumps(
            [["".join(map(str, phase)) for phase in w.get("trajectory", ())] for w in witnesses] if quantum else [],
        ),
        "stage_gate_profiles": json.dumps([{
            "excluded_orbit_states": item["excluded_orbit_states"],
            "initial": item["plan"]["initial"], "oracle": item["plan"]["oracle"],
            "diffuser": item["plan"]["diffuser"], "witness": item["plan"]["witness"],
            "executed_by_round": item["executed_gate_profiles"],
        } for item in result.get("stages", [])], separators=(",", ":")),
    }


def plot(rows, path):
    import matplotlib.pyplot as plt

    panel = [row for row in rows if row["id"] in ("yeast15-sparse-h5", "case16-sparse-h2", "bbm18-sparse-h8")]
    labels = [f'{row["total_variables"]} variables (H={row["horizon"]})' for row in panel]
    fig, axes = plt.subplots(1, 2, figsize=(9.2, 2.9), layout="constrained")
    for ax, key, title, formatter in (
        (axes[0], "logical_qubits", "Logical circuit wires", lambda n: f"{n:,}"),
        (axes[1], "peak_sparse_support", "Peak live amplitudes", lambda n: f"{n:,}"),
    ):
        values = [row[key] for row in panel]
        bars = ax.barh(labels, values, color=["#285f7a", "#4f8096", "#73a4ae"])
        ax.bar_label(bars, labels=[formatter(n) for n in values], padding=4, fontsize=9)
        ax.set_xlim(0, max(values)*1.22)
        ax.invert_yaxis()
        ax.set_title(title, loc="left", fontsize=11)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.tick_params(axis="y", length=0)
        ax.grid(axis="x", alpha=.18)
        ax.set_axisbelow(True)
    fig.savefig(path, dpi=160)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("records", type=Path)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--plot", type=Path)
    args = parser.parse_args()
    rows = sorted((read_worker(path) for path in args.records.glob("*.jsonl")),
                  key=lambda row: (row["total_variables"], row["id"]))
    if not rows:
        parser.error("No benchmark JSONL records found")
    with args.csv.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    if args.plot:
        plot(rows, args.plot)


if __name__ == "__main__":
    main()
