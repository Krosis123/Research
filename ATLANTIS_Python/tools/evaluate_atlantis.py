"""Rebuild the Phase 5D evidence index and comparisons without new simulation."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from statistics import median

DOCS = Path(__file__).resolve().parents[1] / 'docs'
SOURCES = {
    'backend_scaling': ['PILOT_RESULTS', 'PILOT_CAPPED_RESULTS'],
    'cpu_gpu_parity': ['PHASE2A_RESULTS', 'TENSORNET_RESULTS', 'CPU_MPS_RESULTS', 'MPS_RESULTS'],
    'adaptive_compression': ['COMPRESSION_RESULTS'],
    'hybrid': ['MODULAR_RESULTS', 'GROUPED_RESULTS', 'EXTERNAL_GRN_RESULTS', 'BIOLOGICAL_BASIN_RESULTS'],
    'coherent_search': ['GROUPED_SEARCH_RESULTS', 'UNKNOWN_SEARCH_RESULTS', 'COMPACT_SEARCH_RESULTS'],
    'compilers': ['REVERSIBLE_TENSOR', 'REVERSIBLE_STATEVECTOR', 'DEPENDENCY_TENSOR',
                  'DEPENDENCY_STATEVECTOR', 'FACTORED_SEARCH_AUDIT', 'FACTORED_TENSOR', 'FACTORED_VALIDATION',
                  'LIFETIME_AUDIT', 'LIFETIME_TENSOR'],
}
JSON_OBJECTS = frozenset(SOURCES['cpu_gpu_parity'])
COMPILER_COSTS = ('width', 'cx', 'depth')
TENSOR_COSTS = (*COMPILER_COSTS, 'seconds', 'pool_bytes', 'max_error')


def load(name):
    path = DOCS / f'GPU_{name}.{"json" if name in JSON_OBJECTS else "jsonl"}'
    raw = path.read_bytes()
    if name in JSON_OBJECTS:
        data = json.loads(raw)
    else:
        data = [json.loads(line) for line in raw.splitlines() if line.strip()]
    return data, dict(file=path.name, sha256=hashlib.sha256(raw).hexdigest(), entries=len(data))


def frontier(rows, costs):
    """Return nondominated names over complete evidence for a single workload."""
    comparable = [row for row in rows if all(row.get(k) is not None for k in costs)]

    def dominates(a, b):
        return (all(a[k] <= b[k] for k in costs) and any(a[k] < b[k] for k in costs))

    return [r['name'] for r in comparable if not any(dominates(other, r) for other in comparable)]


def summarize_workload(rows):
    # Probability error is a correctness admission criterion, with residual
    # roundoff retained separately rather than rewarded as a speed objective.
    timing_costs = tuple(k for k in TENSOR_COSTS if k != 'max_error')
    valid = [row for row in rows if row.get('max_error') is not None and row['max_error'] <= 1e-10]
    return dict(rows=rows, compile_frontier=frontier(rows, COMPILER_COSTS),
                measured_frontier=frontier(valid, timing_costs),
                measured_costs=timing_costs,
                unranked=[row['name'] for row in rows if row not in valid
                          or any(row.get(k) is None for k in timing_costs)])


def compiler_workloads(data):
    results = {}
    for fixture in ('rossini4', 'giacomantonio5'):
        variants = []
        for row in data['REVERSIBLE_TENSOR']:
            if row['network'] != fixture or row['horizon'] != 5:
                continue
            run = next(item for item in row['runs'] if item['method'] == 'contraction')
            variants.append(dict(name=row['compiler'], width=row['qubits'], cx=row['two_qubit'],
                                 depth=row['depth'], compile_s=row['compilation_s'],
                                 seconds=run['execution_s'], pool_bytes=run['pool_reserved_bytes'],
                                 max_error=run['max_probability_error']))
        for row in data['DEPENDENCY_TENSOR']:
            if row['network'] != fixture or row['horizon'] != 5:
                continue
            run = next(item for item in row['runs'] if item['method'] == 'contraction')
            variants.append(dict(name='dependency_cone', width=row['logical_qubits'],
                                 cx=row['gate_counts'].get('cx', 0), depth=row['depth'],
                                 compile_s=row['transpilation_s'], seconds=run['execution_s'],
                                 pool_bytes=run['pool_reserved_bytes'],
                                 max_error=run['max_probability_error']))
        results[f'{fixture}:terminal_h5'] = summarize_workload(variants)

    audit = next(row for row in data['FACTORED_SEARCH_AUDIT']
                 if row['fixture'] == 'budding-yeast-taoma15' and row['horizon'] == 2)
    variants = []
    for row in audit['candidates']:
        variant = dict(name=row['method'], width=row.get('width'), cx=row.get('search_cx'),
                       depth=row.get('search_depth'), oracle_compile_s=row.get('compilation_s'))
        runs = [run for run in (data['FACTORED_TENSOR'] + data['FACTORED_VALIDATION']) if run['fixture'] == audit['fixture']
                and run['horizon'] == 2 and run['builder'] == row['method'] and run.get('method') == 'contraction']
        if runs:
            variant.update(seconds=median(r['execution_s'] for r in runs),
                           pool_bytes=median(r['pool_reserved_bytes'] for r in runs),
                           max_error=max(r['max_probability_error'] for r in runs))
        if 'reason' in row:
            variant['reason'] = row['reason']
        variants.append(variant)
    settings = None
    for row in data['LIFETIME_AUDIT']:
        if row['kind'] == 'configuration':
            settings = row
        if row['kind'] == 'compile' and settings['fixture'] == audit['fixture']:
            name = f"scratch_greedy={settings['greedy']},cap={settings['capacity']},hybrid={settings['hybrid']}"
            if any(v['name'] == name for v in variants):
                continue
            variants.append(dict(name=name, width=row['qubits'], cx=row['cx'], depth=row['depth'],
                                 compile_s=row['compilation_s']))
    results['yeast:terminal_h2_four_outputs'] = summarize_workload(variants)

    for item in data['COMPACT_SEARCH_RESULTS']:
        if item['mode'] != 'search':
            continue
        rows = [dict(resources, name=name, width=resources['wires']) for name, resources in item['resources'].items()]
        results[f"{item['fixture']}:clean_phase_oracle"] = summarize_workload(rows)
    return results


def replay_prefix(trial, targets, *, query_cap, update_cap, equivalent_cap, period):
    """Rescore completed events. Costs must fit before their outcomes count."""
    queries = updates = 0
    for rounds, _, cost, cycle in trial['events']:
        queries += rounds
        updates += cost
        if queries > query_cap or updates > update_cap or 4*period*queries+updates > equivalent_cap:
            return False
        if cycle is not None and tuple(cycle) in targets:
            return True
    return False


def search_comparisons(data):
    results = []
    for name in ('UNKNOWN_SEARCH_RESULTS', 'COMPACT_SEARCH_RESULTS'):
        for row in data[name]:
            if row.get('mode', 'search') != 'search':
                continue
            targets = set(map(tuple, row['target_cycles']))
            profiles = row['gpu_circuits']
            summary = dict(fixture=row['fixture'], source=name, seeds=row['seeds'],
                           measured_gpu_runs=len(profiles), caching='marginal cache shared across seeds',
                           max_wires=max(p['width'] for p in profiles),
                           simulation_plus_transfer_s=sum(p['seconds'] for p in profiles),
                           compile_s=sum(p['compilation_s'] for p in profiles),
                           construction_s=sum(p['build_s'] for p in profiles),
                           post_reference_s=row['evaluation_s'], preprocessing_s=row['preprocessing_s'],
                           policies={})
            for method, group in row['policies'].items():
                result = {key: value for key, value in group.items() if key != 'trials'}
                result['campaign_trial_s'] = sum(t['runtime_s'] for t in group['trials'])
                for label, limits in [('queries_24', (24, 10**9, 10**9)),
                                      ('verification_8', (10**9, 8, 10**9)),
                                      ('compact_equivalent_24', (10**9, 10**9, 24))]:
                    if label.startswith('compact') and name != 'COMPACT_SEARCH_RESULTS':
                        continue
                    if label.startswith('queries') and method != 'bbht':
                        continue
                    result[label] = sum(replay_prefix(t, targets, query_cap=limits[0],
                        update_cap=limits[1], equivalent_cap=limits[2], period=row['period'])
                        for t in group['trials'])
                summary['policies'][method] = result
            results.append(summary)
    return results


def backend_scaling(rows):
    summary = {}
    for backend in sorted({r['backend'] for r in rows}):
        trials = [r for r in rows if r['backend'] == backend]
        passed = [r for r in trials if r['status'] == 'pass']
        summary[backend] = dict(status_counts=dict(Counter(r['status'] for r in trials)),
                                max_successful_wires=max((r['qubits'] for r in passed), default=None),
                                sampled=True)
    return summary


def biological_summary(data):
    phase4 = data['MODULAR_RESULTS']
    results = []
    local = [r for r in phase4 if r.get('engine') == 'statevector'
             and r['fixture'] in ('budding-yeast-taoma15', 'case3')]
    grouped = [r for r in data['GROUPED_RESULTS'] if r['group_width'] == 16 and
               r['fixture'] in ('budding-yeast-taoma15', 'case3')]
    external = [dict(r, fixture='bbm242') for r in data['EXTERNAL_GRN_RESULTS'] if r['mode'] == 'statevector']
    for method, records in [('local', local), ('grouped', grouped+external)]:
        for r in records:
            modules = r['modules']
            results.append(dict(fixture=r['fixture'], method=method, variables=r['genes'],
                                starts=r['trajectories'], horizon=r['horizon'], exhaustive=r['exhaustive'],
                                circuits=len(modules), max_wires=max(m['width'] for m in modules),
                                cx=sum(m['cx'] for m in modules), compilation_s=sum(m['compilation_s'] for m in modules),
                                simulation_plus_transfer_s=sum(m['seconds'] for m in modules),
                                module_wall_s=r['quantum_tables_s'], classical_orchestration_s=r['orchestration_s'],
                                cpu_reference_s=r['full_cpu_s'], max_gpu_sampled_mib=r['gpu_sampled_peak_mib'],
                                observed_end_to_end_s=r.get('end_to_end_s', r.get('wall_s')),
                                basin_error=r.get('basin_error')))
    return results


def wall_comparison(records):
    targets = {tuple(x) for row in records if row['fixture'] == 'rare-shift13' and row['mode'] == 'search'
               for x in row['target_cycles']}
    record = next(row for row in records if row['fixture'] == 'rare-shift13' and row['mode'] == 'wall')
    return {method: dict(trials=len(trials),
                         hits=sum(any(tuple(c) in targets for c in t['cycles']) for t in trials),
                         median_wall_s=median(t['wall_s'] for t in trials))
            for method in sorted({t['method'] for t in record['trials']})
            for trials in [[t for t in record['trials'] if t['method'] == method]]}


def evaluate():
    data = {}
    inventory = {}
    for category, files in SOURCES.items():
        inventory[category] = []
        for source in files:
            data[source], entry = load(source)
            inventory[category].append(entry)
    return dict(inventory=inventory, backends=backend_scaling(data['PILOT_RESULTS'] +
                data['PILOT_CAPPED_RESULTS']), compilers=compiler_workloads(data),
                search=search_comparisons(data), uncached_wall_comparison=wall_comparison(data['COMPACT_SEARCH_RESULTS']),
                hybrid=biological_summary(data), biological_basin_pilots=data['BIOLOGICAL_BASIN_RESULTS'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    result = json.dumps(evaluate(), indent=2, allow_nan=False)+'\n'
    if args.output is None:
        print(result, end='')
    else:
        args.output.write_text(result, encoding='utf-8')


if __name__ == '__main__':
    main()
