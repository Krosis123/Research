"""Exact, research-only cuStateVec batches for local reversible circuits."""
from functools import lru_cache
from time import perf_counter

import numpy as np


def reversible_template(circuit, input_count, output_count):
    """Lower the existing X-gate family without evaluating a regulatory rule."""
    gates = []
    for item in circuit.data[input_count:]:
        wires = tuple(circuit.find_bit(wire).index for wire in item.qubits)
        if item.operation.name not in {"x", "cx", "ccx", "mcx"}:
            raise ValueError(f"Unsupported native reversible gate {item.operation.name}")
        if getattr(item.operation, "ctrl_state", (1 << (len(wires)-1))-1) != (1 << (len(wires)-1))-1:
            raise ValueError("Native reversible lowering requires positive controls")
        gates.append((wires[-1], wires[:-1], "x"))
    identity = [(target, (), "i") for target in range(input_count, input_count+output_count)
                if not any(wire == target for wire, _, _ in gates)]
    return tuple(gates+identity)


class NativeBatches:
    def __init__(self, memory_mib=4096, block_mib=128):
        import cupy as cp
        from cuquantum import ComputeType, cudaDataType
        from cuquantum.bindings import custatevec as cvs

        self.cp, self.cvs = cp, cvs
        self.block_bytes = min(block_mib, memory_mib//3)*1024**2
        self.pool = cp.cuda.MemoryPool()
        self.pool.set_limit(size=memory_mib*1024**2)
        self.stream = cp.cuda.Stream(non_blocking=True)
        self.dtype = cudaDataType.CUDA_C_64F
        self.compute = ComputeType.COMPUTE_64F
        self.handle = cvs.create()
        cvs.set_stream(self.handle, self.stream.ptr)
        with cp.cuda.using_allocator(self.pool.malloc), self.stream:
            self.matrices = {"x": cp.asarray([[0, 1], [1, 0]], dtype=cp.complex128),
                             "i": cp.eye(2, dtype=cp.complex128)}
            self.sv = cp.empty(0, dtype=cp.complex128)
            self.work = cp.empty(0, dtype=cp.uint8)
        self.stats = dict(batches=0, circuits=0, gate_calls=0, applied_gates=0, basis_seconds=0.,
                          gate_enqueue_seconds=0., readout_api_seconds=0.,
                          synchronization_seconds=0., device_basis_seconds=0.,
                          device_gate_seconds=0., device_readout_seconds=0., host_probability_bytes=0)
        self.events = tuple(cp.cuda.Event() for _ in range(4))

    def __enter__(self):
        return self

    def __exit__(self, *_):
        try:
            self.stream.synchronize()
        finally:
            self.cvs.destroy(self.handle)
            self._workspace.cache_clear()

    def max_batch(self, width):
        size = self.block_bytes//(16 << width)
        if size < 1:
            raise ValueError("A native statevector exceeds the configured working block")
        return size

    @lru_cache(maxsize=1024)
    def _workspace(self, width, count, controls):
        cvs = self.cvs
        return cvs.apply_matrix_batched_get_workspace_size(
            self.handle, self.dtype, width, count, 1 << width, cvs.MatrixMapType.BROADCAST,
            0, self.matrices["x"].data.ptr, self.dtype, cvs.MatrixLayout.ROW, 0, 1, 1,
            controls, self.compute)

    def run(self, labels, width, gates, outputs):
        """Initialize basis vectors, execute each gate on device, return exact marginals."""
        cp, cvs, stats = self.cp, self.cvs, self.stats
        count, stride, marginal = len(labels), 1 << width, 1 << len(outputs)
        if not 0 < count <= self.max_batch(width):
            raise ValueError("Native batch exceeds the configured working block")
        start = perf_counter()
        workspace = max(self._workspace(width, count, k) for k in {len(g[1]) for g in gates})
        basis, gate, readout, done = self.events
        with cp.cuda.using_allocator(self.pool.malloc), self.stream:
            if self.sv.size < count*stride:
                self.sv = cp.empty(count*stride, dtype=cp.complex128)
            if self.work.size < workspace:
                self.work = cp.empty(workspace, dtype=cp.uint8)
            vector = self.sv[:count*stride].reshape(count, stride)
            probability = cp.empty((count, marginal), dtype=cp.float64)
            basis.record(self.stream)
            vector.fill(0)
            vector[cp.arange(count), cp.asarray(labels)] = 1
            gate.record(self.stream)
            ready = perf_counter()
            for target, controls, kind in gates:
                cvs.apply_matrix_batched(self.handle, vector.data.ptr, self.dtype, width, count, stride,
                                         cvs.MatrixMapType.BROADCAST, 0, self.matrices[kind].data.ptr,
                                         self.dtype, cvs.MatrixLayout.ROW, 0, 1, (target,), 1,
                                         controls, 0, len(controls), self.compute,
                                         self.work.data.ptr if workspace else 0, workspace)
            readout.record(self.stream)
            submitted = perf_counter()
            cvs.abs2sum_array_batched(self.handle, vector.data.ptr, self.dtype, width, count, stride,
                                      probability.data.ptr, marginal, outputs, len(outputs), 0, 0, 0)
            done.record(self.stream)
            processed = perf_counter()
            host = probability.get(stream=self.stream)
            synchronized = perf_counter()
        stats["batches"] += 1
        stats["circuits"] += count
        stats["gate_calls"] += len(gates)
        stats["applied_gates"] += count*len(gates)
        stats["basis_seconds"] += ready-start
        stats["gate_enqueue_seconds"] += submitted-ready
        stats["readout_api_seconds"] += processed-submitted
        stats["synchronization_seconds"] += synchronized-processed
        stats["host_probability_bytes"] += host.nbytes
        for name, a, b in (("basis", basis, gate), ("gate", gate, readout), ("readout", readout, done)):
            stats[f"device_{name}_seconds"] += cp.cuda.get_elapsed_time(a, b)/1000
        return host
