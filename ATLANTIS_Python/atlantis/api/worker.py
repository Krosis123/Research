"""Execute the demonstrated strict BNET hybrid engine in an isolated process."""
from hashlib import sha256
import json
import logging
from multiprocessing import parent_process
import os
from threading import Thread

from .config import exclusive
from .gpu import GPUUnavailable, memory_info
from .schemas import AnalysisConfig, PerturbationConfig, WeightedPAConfig

log = logging.getLogger(__name__)


class AnalysisError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def summarize(raw, rows):
    settings = raw["settings"]
    starts = settings["starts"]
    unresolved = raw["unresolved_trajectories"]
    attractors = [dict(states=item["states"], cycle_length=item["period"],
                       sampled_starts=item["sampled_starts"], sampled_frequency=item["sampled_frequency"],
                       verified=item["verified"]) for item in raw["attractors"]]
    return dict(
        nodes=raw["state_order"], model_sha256=raw["provenance"]["sha256"],
        fixed_inputs=raw["fixed_inputs"], attractors=attractors,
        initial_state_proposals=starts, completed_trajectories=starts-unresolved, unresolved_trajectories=unresolved,
        runtime_seconds=raw["total_seconds"], backend=raw["actual_mode"], backend_description=raw["backend"],
        gpu_memory=dict(device=raw["gpu_device"], sampled_device_peak_mib=raw["sampled_gpu_peak_mib"],
                        sampled_device_baseline_mib=raw["sampled_gpu_baseline_mib"],
                        native_pool_reserved_bytes=raw.get("native_pool_reserved_bytes"),
                        effective_memory_budget_mib=raw["resource_plan"]["effective_memory_mib"]),
        circuit_statistics=dict(
            budget=raw["budget"], budget_unit=raw["resource_plan"].get("budget_unit", "Aer circuit submissions"),
            budget_used=raw["gpu_jobs"] if raw["actual_mode"] == "native" else raw["circuits"],
            statevector_circuits=raw["circuits"], max_wires=raw["max_wires"], compiled_gates=raw["compiled_gates"],
            compiled_max_depth=raw.get("compiled_max_depth"),
            compiled_cx=raw["compiled_cx"], native_profile=raw.get("native_profile"),
            rule_coverage=raw["quantum_regulatory_coverage"],
        ),
        sampling=dict(initialization_domain="sampled", origin="provided" if rows is not None else "generated",
                      law="explicit cohort" if rows is not None else raw["sampling_law"], seed=settings["seed"],
                      proposal_count=starts, cohort_sha256=sha256(rows.tobytes()).hexdigest() if rows is not None else None),
        verification=dict(status="verified_attractors" if attractors else "no_attractor_resolved",
                          method=raw["verification"], verified_attractors=len(attractors),
                          per_update_replay=settings.get("verify_transitions", False),
                          verified_transition_rows=raw["verified_transition_rows"]),
        coverage=dict(exhaustive=False, sampled_domain=True, horizon=settings["horizon"],
                      stop_reason="trajectory_horizon" if unresolved else "sampled_cohort_resolved",
                      classical_regulatory_rule_fallback=raw["classical_regulatory_rule_fallback"],
                      limitations=[
                          "The host proposes a finite cohort and prepares local circuit basis inputs.",
                          "Native GPU circuits simulate local reversible regulatory rules. The host assembles synchronous states and detects cycles.",
                          "Cycle frequencies use the declared cohort denominator, including unresolved trajectories.",
                          "The initial-state domain and network attractors are not certified exhaustive.",
                      ]),
        settings=settings, discovery_status="completed_with_unresolved" if unresolved else "completed",
    )


def discover(network, config, rows, progress, gpu_headroom_mib):
    from ..quantum.bnet_engine import BnetSettings, ExecutionLimit, ExecutionUnavailable, run_bnet

    if len(network.clamped) == network.n:
        raise ValueError("Strict GPU execution requires at least one dynamic regulatory rule")
    domain = config.initial_domain
    starts = len(rows) if rows is not None else (domain.proposal_count or 8)
    if starts * config.horizon * network.n > 32 * 1024**2:
        raise AnalysisError("resource_limit", "Trajectory history exceeds the engine admission budget")
    if config.backend == "native" and config.memory_mib < 3:
        raise AnalysisError("resource_limit", "Native cuStateVec requires at least 3 MiB of working memory")
    settings = BnetSettings(
        mode=config.backend, starts=starts, horizon=config.horizon, distribution=domain.distribution,
        seed=config.seed, memory_mib=config.memory_mib, timeout=config.timeout_seconds,
        compiler=config.compiler, circuit_budget=config.circuit_budget,
    )
    free, _ = memory_info()
    if free < (settings.memory_mib + gpu_headroom_mib) * 1024**2:
        raise AnalysisError("resource_limit", "Available VRAM is below the requested budget plus GPU headroom")
    try:
        raw = run_bnet(network, settings, initial_states=rows,
                       verify_transitions=config.verify_transitions, progress=progress)
    except ExecutionLimit as error:
        code = "timeout" if "deadline" in str(error).lower() else "resource_limit"
        raise AnalysisError(code, str(error)) from error
    except ExecutionUnavailable as error:
        code = "gpu_unavailable" if "telemetry is unavailable" in str(error) else "resource_limit"
        raise AnalysisError(code, str(error)) from error
    raw["settings"]["verify_transitions"] = config.verify_transitions
    return summarize(raw, rows)


def apply_perturbations(network, perturbations):
    perturbed = network.copy()
    applied = []
    seen = set()
    for change in perturbations:
        name = network.names[network.index(change.node)]
        if name in seen:
            raise ValueError(f"Duplicate perturbation for {name}")
        seen.add(name)
        perturbed.clamped[name] = int(change.kind == "constitutive_activation")
        applied.append(dict(node=name, kind=change.kind))
    if len(perturbed.clamped) == perturbed.n:
        raise ValueError("The perturbation leaves no dynamic regulatory rule for strict GPU execution")
    for group in network.metadata.get("threshold_groups", []):
        values = [perturbed.clamped[name] for name in group if name in perturbed.clamped]
        if any(a < b for a, b in zip(values, values[1:])):
            raise ValueError("Perturbations conflict with the declared threshold encoding")
    return perturbed, applied


def compare(baseline, perturbed):
    def cycles(result):
        return {tuple(map(tuple, attractor["states"])) for attractor in result["attractors"]}

    control, treatment = cycles(baseline), cycles(perturbed)
    return dict(observed_in_both=sorted(control & treatment), baseline_only=sorted(control - treatment),
                perturbed_only=sorted(treatment - control),
                interpretation="Observed cycle sets in bounded cohorts. An absent cycle may have gone undetected.")


def analyze_weighted(files, config_data, send_progress, gpu_headroom_mib):
    from .. import tison
    from ..weighted_pa import weighted_cuda, weighted_network

    config = WeightedPAConfig.model_validate(config_data)
    try:
        network = weighted_network(files["network"].encode(), files["name"])
    except (ValueError, TypeError) as error:
        raise AnalysisError("invalid_weighted_network", str(error)) from error
    states = tison.initial_states(network, files["initial_states"].encode()) if "initial_states" in files else None
    fates = tison.cell_fates(network, files["cell_fates"].encode()) if "cell_fates" in files else None
    free, _ = memory_info()
    if free < (config.memory_mib + gpu_headroom_mib) * 1024**2:
        raise AnalysisError("resource_limit", "Available VRAM is below the requested budget plus GPU headroom")
    outcome = weighted_cuda(network, states, noise=config.noise, degradation=config.degradation,
                            max_steps=config.max_steps, error=config.precision, prune=config.prune,
                            memory_mib=config.memory_mib, progress=send_progress)
    state_rows, probabilities = outcome.states.tolist(), outcome.probabilities.tolist()
    result = dict(backend=config.backend, nodes=network.names, model_sha256=network.metadata["source"]["sha256"],
                  model_format=network.metadata["source"]["format"], states=state_rows, probabilities=probabilities,
                  iterations=outcome.iterations, converged=outcome.converged, flux_residual_inf=outcome.residual,
                  probability_mass=float(outcome.probabilities.sum()),
                  state_space="pruned" if config.prune else "full" if states is None else "explicit",
                  runtime_seconds=outcome.runtime_seconds, gpu_pool_reserved_bytes=outcome.pool_reserved_bytes,
                  settings=config.model_dump())
    if fates is not None:
        matches = [fates.classify([state]) for state in state_rows]
        propensities = dict.fromkeys((label for label, _ in fates.conditions), 0.)
        unclassified = 0.
        for weight, labels in zip(probabilities, matches, strict=True):
            if labels:
                share = weight / len(labels) if config.fate_allocation == "non_mutual" else weight
                for label in labels:
                    propensities[label] += share
            else:
                unclassified += weight
        result.update(cell_fates=matches,
                      cell_fate_summary=dict(allocation=config.fate_allocation, propensities=propensities,
                                             unclassified_probability=unclassified))
    return result


def analyze(kind, data, config_data, send_progress, gpu_headroom_mib):
    import numpy as np
    from .. import tison

    send_progress(0.0, "Parsing network")
    files = (dict(network=data.decode("utf-8"), format="bnet", name="network.bnet")
             if isinstance(data, bytes) else json.loads(data))
    if kind == "weighted_pa":
        return analyze_weighted(files, config_data, send_progress, gpu_headroom_mib)
    config = (PerturbationConfig if kind in ("pa", "perturbation") else AnalysisConfig).model_validate(config_data)
    try:
        network = tison.load_network(files["network"].encode(), format=files["format"], name=files["name"],
                                     **config.model.model_dump())
    except (ValueError, RecursionError, TypeError) as error:
        code = "invalid_bnet" if files["format"] == "bnet" else "invalid_tison_network"
        raise AnalysisError(code, str(error)) from error
    if "fixed_nodes" in files:
        network = tison.with_fixed_nodes(network, files["fixed_nodes"].encode())

    missing = [name for name in network.metadata["external_inputs"] if name not in network.clamped]
    if missing:
        raise ValueError("Provide fixed input values for: " + ", ".join(missing))

    domain = config.initial_domain
    rows = np.array(domain.states, dtype=np.uint8) if domain.states is not None else None
    if "initial_states" in files:
        if rows is not None or domain.proposal_count is not None or domain.distribution != "uniform":
            raise ValueError("Supply a custom state CSV or JSON sampling settings")
        rows = tison.initial_states(network, files["initial_states"].encode())
        if len(rows) > 256:
            raise ValueError("A V1 trajectory job accepts at most 256 starting rows")
    if rows is not None and (rows.ndim != 2 or rows.shape[1] != network.n):
        raise ValueError("Explicit cohort rows must match the network node order and width")
    fates = tison.cell_fates(network, files["cell_fates"].encode()) if "cell_fates" in files else None

    def run(model, cohort, phase, start, end):
        send_progress(start, f"{phase}: planning GPU trajectory execution")
        result = discover(
            model, config, cohort,
            lambda tick, horizon, active: send_progress(
                start + (end-start)*tick/horizon, f"{phase}: tick {tick}/{horizon}, {active} trajectories updated"),
            gpu_headroom_mib,
        )
        if fates is not None:
            result["cell_fate_summary"] = fates.annotate(result["attractors"], config.fate_allocation)
        return result

    if kind == "da":
        return run(network, rows, "DA", .05, .95)
    perturbed, applied = apply_perturbations(network, config.perturbations)
    baseline = run(network, rows, "Baseline", .05, .48)
    projected = rows.copy() if rows is not None else None
    if projected is not None:
        for name, bit in perturbed.clamped.items():
            projected[:, perturbed.index(name)] = bit
    treatment = run(perturbed, projected, "Perturbed", .50, .95)
    return dict(baseline=baseline, perturbed=treatment, applied_perturbations=applied,
                comparison=compare(baseline, treatment))


def run_job(job_id, kind, data, config_data, sender, gpu_headroom_mib, execution_lock):
    parent = parent_process()

    def watch_parent():
        parent.join()
        os._exit(1)

    Thread(target=watch_parent, daemon=True).start()
    try:
        lease = exclusive(execution_lock, timeout=config_data["timeout_seconds"])
        try:
            result = analyze(kind, data, config_data, lambda *args: sender.send(("progress", args)), gpu_headroom_mib)
        finally:
            lease.close()
        sender.send(("success", result))
    except (AnalysisError, GPUUnavailable, MemoryError, ValueError) as error:
        code = "invalid_configuration"
        if isinstance(error, AnalysisError):
            code = error.code
        elif isinstance(error, GPUUnavailable):
            code = "gpu_unavailable"
        elif isinstance(error, MemoryError):
            code = "resource_limit"
        sender.send(("failure", dict(code=code, message=str(error)[:1000] or code)))
    except Exception:
        log.exception("ATLANTIS job %s failed", job_id)
        sender.send(("failure", dict(code="execution_failed", message="ATLANTIS could not complete this execution. See server logs.")))
    finally:
        sender.close()
