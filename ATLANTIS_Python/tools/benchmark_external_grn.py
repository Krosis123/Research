"""Fetch a pinned published catalog model and validate grouped hybrid dynamics."""
import argparse
import csv
from hashlib import sha256
from io import StringIO
import json
import re
from time import perf_counter
from urllib.parse import quote
from urllib.request import urlopen

from atlantis.expressions import ExpressionRule
from atlantis.model import Network
from atlantis.quantum.adapter import QuantumNetwork
from benchmark_modular import benchmark, gpu_profile, structural


REVISION = '314b2fed94689c38d3aaaf8101ed622b3501c7f7'
MODEL = '[id-242]__[var-286]__[in-85]__[RHEUMATOID-ARTHRITIS-FIBROBLAST]'
URL = f'https://raw.githubusercontent.com/sybila/biodivine-boolean-models/{REVISION}/models/{quote(MODEL)}/model.bnet'
TOKEN = re.compile(r'[A-Za-z_]\w*')


def import_model(raw):
    rows = list(csv.reader(StringIO(raw.decode('utf-8')), skipinitialspace=True))
    if rows[0] != ['targets', 'factors'] or len(rows) != 287:
        raise ValueError('Unexpected catalog table structure')
    rules = dict(rows[1:])
    if len(rules) != 286:
        raise ValueError('Duplicate or missing target rules')
    inputs = sorted(set().union(*(set(TOKEN.findall(rule)) for rule in rules.values())) - rules.keys())
    if len(inputs) != 85:
        raise ValueError('Unexpected unbound inputs in pinned catalog')
    names = list(rules)+inputs
    compiled = [ExpressionRule(rules[name], names) if name in rules else None for name in names]
    return Network(names, rules=compiled, name='BBM242 RA-FLS', metadata={'external_inputs': inputs})


def main():
    import resource

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['structure', 'statevector'])
    args = parser.parse_args()
    with urlopen(URL, timeout=20) as source:
        raw = source.read(128*1024+1)
    if len(raw) > 128*1024:
        raise ValueError('External model size limit exceeded')
    start = perf_counter()
    network = import_model(raw)
    compatible = network.copy()
    inputs = network.metadata['external_inputs']
    reasons = {}
    for g, rule in enumerate(network.rules):
        if rule is None:
            reasons[g] = 'published free input held constant'
            continue
        try:
            if len(rule.sources) > 15:
                raise ValueError('Declared fan-in exceeds the 16-wire pilot cap')
            rule.anf()
        except ValueError as exc:
            reasons[g] = str(exc)
            compatible.rules[g] = None  # Excluded from all quantum modules.
    net = QuantumNetwork(compatible)
    row = dict(url=URL, sha256=sha256(raw).hexdigest(), publication='10.1038/s41746-024-01396-y',
               genes=network.n, regulated_targets=286, external_inputs=network.metadata['external_inputs'],
               input_policy='externals drawn once and held constant; synchronous internal updates',
               preprocess_s=perf_counter()-start)
    row.update(structural(network, None))
    row.update(quantum_targets=network.n-len(reasons),
               cpu_internal_rules={network.names[g]: reason for g, reason in reasons.items()
                                   if network.names[g] not in inputs})
    if args.mode == 'statevector':
        row.update(gpu_profile(lambda: benchmark(network, net, 'statevector', 'bbm242',
                                               group_width=16, classical_targets=tuple(reasons))))
    row.update(mode=args.mode, wall_s=perf_counter()-start,
               process_peak_rss_mib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024)
    print(json.dumps(row))


if __name__ == '__main__':
    main()
