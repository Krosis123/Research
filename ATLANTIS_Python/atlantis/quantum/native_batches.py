"""Exact, research-only cuStateVec batches for local reversible circuits."""
from collections import Counter, OrderedDict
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
    def __init__(self, memory_mib=4096, block_mib=128, *, reuse_buffer=True, sync_each_gate=False):
        import cupy as cp
        from cuquantum import ComputeType, cudaDataType
        from cuquantum.bindings import custatevec as cvs

        self.cp, self.cvs = cp, cvs
        self.reuse_buffer, self.sync_each_gate = reuse_buffer, sync_each_gate
        self.block_bytes = min(block_mib, memory_mib//3)*1024**2
        self.pool = cp.cuda.MemoryPool()
        nonpooled_bytes = 0 if reuse_buffer else self.block_bytes
        self.pool.set_limit(size=memory_mib*1024**2-nonpooled_bytes)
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
                          device_gate_seconds=0., device_readout_seconds=0., host_probability_bytes=0,
                          graph_captures=0, graph_launches=0, graph_evictions=0, padded_statevectors=0)
        self.events = tuple(cp.cuda.Event() for _ in range(4))
        self.graph_limit = 0
        self.graphs = OrderedDict()
        self.warm_shapes = Counter()

    def __enter__(self):
        return self

    def __exit__(self, error_type, error, traceback):
        try:
            try:
                self.stream.synchronize()
            finally:
                self.graphs.clear()
                self.cvs.destroy(self.handle)
        except Exception as cleanup:
            if error is None:
                raise
            error.add_note(f"GPU cleanup also failed: {cleanup}")
        finally:
            self._workspace.cache_clear()

    def enable_graphs(self, limit):
        """Reserve a stable address before capturing any gate launches."""
        if not 1 <= limit <= 256 or not self.reuse_buffer or self.sync_each_gate:
            raise ValueError("CUDA Graphs require a bounded cache, persistent buffers and stream-ordered execution")
        with self.cp.cuda.using_allocator(self.pool.malloc), self.stream:
            self.sv = self.cp.empty(self.block_bytes//16, dtype=self.cp.complex128)
        self.graph_limit = limit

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

    def _enqueue(self, vector, width, count, gates, workspace):
        cvs = self.cvs
        for target, controls, kind in gates:
            cvs.apply_matrix_batched(self.handle, vector.data.ptr, self.dtype, width, count, 1 << width,
                                     cvs.MatrixMapType.BROADCAST, 0, self.matrices[kind].data.ptr,
                                     self.dtype, cvs.MatrixLayout.ROW, 0, 1, (target,), 1,
                                     controls, 0, len(controls), self.compute,
                                     self.work.data.ptr if workspace else 0, workspace)
            if self.sync_each_gate:
                self.stream.synchronize()

    def _dispatch(self, vector, width, count, gates, workspace, capture):
        if not capture:
            self._enqueue(vector,width,count,gates,workspace)
            self.stats["gate_calls"] += len(gates)
            return
        key = width,count,gates
        node = self.graphs.get(key)
        if node is None:
            if len(self.warm_shapes)>4*self.graph_limit:
                self.warm_shapes.clear()
            self.warm_shapes[key] += 1
            if self.warm_shapes[key]<3:
                self._enqueue(vector,width,count,gates,workspace)
                self.stats["gate_calls"] += len(gates)
                return
            self.stream.begin_capture()
            try:
                self._enqueue(vector,width,count,gates,workspace)
            finally:
                node = self.stream.end_capture()
            self.stats["gate_calls"] += len(gates)
            self.stats["graph_captures"] += 1
            if len(self.graphs)==self.graph_limit:
                self.graphs.popitem(last=False)
                self.stats["graph_evictions"] += 1
            self.graphs[key] = node
        else:
            self.graphs.move_to_end(key)
        node.launch(self.stream)
        self.stats["graph_launches"] += 1

    def run(self, labels, width, gates, outputs):
        """Initialize basis vectors, execute each gate on device, return exact marginals."""
        cp, cvs, stats = self.cp, self.cvs, self.stats
        useful, stride, marginal = len(labels), 1 << width, 1 << len(outputs)
        count = useful
        if not 0 < count <= self.max_batch(width):
            raise ValueError("Native batch exceeds the configured working block")
        capture = bool(self.graph_limit and len(gates)>=8)
        if capture:
            count = min(self.max_batch(width),1 << (useful-1).bit_length())
            if count>useful:
                labels = np.pad(labels,(0,count-useful))
        start = perf_counter()
        workspace = max(self._workspace(width, count, k) for k in {len(g[1]) for g in gates})
        basis, gate, readout, done = self.events
        with cp.cuda.using_allocator(self.pool.malloc), self.stream:
            if self.reuse_buffer:
                if self.sv.size < count*stride:
                    self.sv = cp.empty(count*stride, dtype=cp.complex128)
                vector = self.sv[:count*stride].reshape(count, stride)
            else:
                memory = cp.cuda.Memory(count*stride*16)
                pointer = cp.cuda.MemoryPointer(memory, 0)
                vector = cp.ndarray((count,stride), dtype=cp.complex128, memptr=pointer)
            if self.work.size < workspace:
                # A captured operation must never retain a freed workspace address.
                self.graphs.clear()
                self.work = cp.empty(workspace, dtype=cp.uint8)
            probability = cp.empty((count, marginal), dtype=cp.float64)
            basis.record(self.stream)
            vector.fill(0)
            vector[cp.arange(count), cp.asarray(labels)] = 1
            gate.record(self.stream)
            ready = perf_counter()
            self._dispatch(vector,width,count,gates,workspace,capture)
            readout.record(self.stream)
            submitted = perf_counter()
            cvs.abs2sum_array_batched(self.handle, vector.data.ptr, self.dtype, width, count, stride,
                                      probability.data.ptr, marginal, outputs, len(outputs), 0, 0, 0)
            done.record(self.stream)
            processed = perf_counter()
            host = probability[:useful].get(stream=self.stream)
            synchronized = perf_counter()
        stats["batches"] += 1
        stats["circuits"] += useful
        stats["padded_statevectors"] += count-useful
        stats["applied_gates"] += count*len(gates)
        stats["basis_seconds"] += ready-start
        stats["gate_enqueue_seconds"] += submitted-ready
        stats["readout_api_seconds"] += processed-submitted
        stats["synchronization_seconds"] += synchronized-processed
        stats["host_probability_bytes"] += host.nbytes
        for name, a, b in (("basis", basis, gate), ("gate", gate, readout), ("readout", readout, done)):
            stats[f"device_{name}_seconds"] += cp.cuda.get_elapsed_time(a, b)/1000
        return host
