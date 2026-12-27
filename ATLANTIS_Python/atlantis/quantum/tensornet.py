"""cuTensorNet executor for ideal circuits with terminal measurements."""

from time import perf_counter


def terminal_measurements(circuit):
    """Return sampling modes in Qiskit count-string order."""
    measurement_map = {}
    for item in circuit.data:
        if item.operation.name == 'measure':
            bit = circuit.find_bit(item.clbits[0]).index
            if bit in measurement_map:
                raise ValueError('cuTensorNet requires distinct classical measurement destinations')
            measurement_map[bit] = circuit.find_bit(item.qubits[0]).index
    if (len(circuit.cregs) != 1 or not measurement_map
            or len(measurement_map) != circuit.num_clbits
            or len(set(measurement_map.values())) != circuit.num_clbits):
        raise ValueError('cuTensorNet requires one fully measured classical register with distinct sources')
    unitary = circuit.remove_final_measurements(inplace=False)
    if unitary.num_clbits or any(item.operation.name in ('measure', 'reset') for item in unitary.data):
        raise ValueError('cuTensorNet executor requires a unitary circuit with terminal measurements')
    return unitary, tuple(measurement_map[bit] for bit in reversed(range(circuit.num_clbits)))


def tensornet_counts(qc, shots, *, method='statevector', seed=0, max_depth=200000,
                     max_gates=500000, max_memory_mb=1024, noise_probability=0, precision='double',
                     mps=False, mps_max_bond_dimension=None, mps_truncation_threshold=0, mps_exact=False):
    if method != 'statevector' or noise_probability:
        raise ValueError('cuTensorNet executor supports ideal quantum circuits')
    if not 1 <= max_memory_mb <= 4096:
        raise ValueError('cuTensorNet GPU memory budget must be between 1 and 4096 MiB')
    if precision not in ('single', 'double'):
        raise ValueError('Unsupported cuTensorNet precision')
    try:
        import cupy as cp
        from cuquantum.tensornet import NetworkOptions
        from cuquantum.tensornet.experimental import MPSConfig, NetworkState, TNConfig
    except (ImportError, OSError) as error:
        raise RuntimeError('cuTensorNet requires the isolated cuQuantum and CuPy GPU environment') from error
    from qiskit import transpile

    started = perf_counter()
    compiled = transpile(qc, basis_gates=['u', 'cx'], optimization_level=0, seed_transpiler=seed)
    if compiled.depth() > max_depth or compiled.size() > max_gates:
        raise ValueError('Transpiled depth/gate budget exceeded')
    unitary, modes = terminal_measurements(compiled)
    if mps and unitary.num_qubits < 2:
        raise ValueError('cuTensorNet MPS requires at least two qubits')
    if mps_exact:
        if not mps or mps_truncation_threshold:
            raise ValueError("Untruncated MPS requires zero discarded-weight cutoff")
        if mps_max_bond_dimension is not None and mps_max_bond_dimension < 1 << (unitary.num_qubits//2):
            raise ValueError("Explicit exact MPS extent must cover the full Schmidt-rank bound")
    cutoffs = dict(abs_cutoff=0, rel_cutoff=0, discarded_weight_cutoff=0) if mps_exact else dict(
        discarded_weight_cutoff=mps_truncation_threshold or None)
    config = (MPSConfig(max_extent=mps_max_bond_dimension,
                        discarded_weight_cutoff=mps_truncation_threshold or None,
                        mpo_application='exact') if mps else TNConfig())
    compilation_s = perf_counter() - started
    started = perf_counter()
    budget = max_memory_mb * 1024**2
    dtype = 'complex64' if precision == 'single' else 'complex128'
    try:
        if cp.cuda.runtime.getDeviceCount() < 1:
            raise RuntimeError('cuTensorNet requires a visible NVIDIA GPU')
        with cp.cuda.Device(0):
            pool = cp.cuda.MemoryPool()
            pool.set_limit(size=budget)
            with cp.cuda.using_allocator(pool.malloc):
                options = NetworkOptions(device_id=0, memory_limit=budget)
                with NetworkState.from_circuit(unitary, dtype=dtype, backend='cupy',
                                               config=config, options=options) as state:
                    counts = state.compute_sampling(shots, modes=modes, seed=seed % 2**32 or 1)
                    bonds = [int(tensor.shape[-1]) for tensor in state.compute_output_state()[:-1]] if mps else None
                    cp.cuda.get_current_stream().synchronize()
                pool_bytes = pool.total_bytes()
    except (cp.cuda.memory.OutOfMemoryError, cp.cuda.runtime.CUDARuntimeError) as error:
        raise RuntimeError(f'cuTensorNet GPU execution failed with a {max_memory_mb} MiB budget: {error}') from error
    if sum(counts.values()) != shots or any(len(key) != len(modes) for key in counts):
        raise RuntimeError('cuTensorNet returned an invalid terminal histogram')
    return {key: int(value) for key, value in counts.items()}, {
        'compiled_depth': compiled.depth(), 'compiled_size': compiled.size(),
        'compiled_2q_count': compiled.count_ops().get('cx', 0),
        'transpiled_qubits': compiled.num_qubits,
        'transpiled_ancillas': compiled.num_ancillas,
        'transpilation_s': compilation_s, 'execution_s': perf_counter() - started,
        'device': 'GPU', 'device_id': 0, 'method': 'cuTensorNet MPS' if mps else 'cuTensorNet',
        'simulation_precision': precision, 'mps_final_bonds': bonds,
        'memory_budget_mib': max_memory_mb, 'cupy_pool_reserved_bytes': pool_bytes,
    }
