"""CUDA tensor simulation of mixed-polarity phase gates and Grover diffusion."""
from contextlib import contextmanager
from time import perf_counter

import numpy as np
from qiskit.circuit.library import HGate


class ProductSearch:
    def __init__(self, cp, oracle, state, uniform, contraction, pool):
        self.cp = cp
        self.width = oracle.width
        self.indices = oracle.tensor_indices()
        self.state = state
        self.tensor = state.reshape((2,)*self.width, order="F")
        self.uniform = uniform
        self.contraction = contraction
        self.pool = pool
        self.rounds = 0
        self.reflect = cp.ElementwiseKernel(
            "complex128 psi, complex128 ray, complex128 projection", "complex128 out",
            "out = 2.0 * projection * ray - psi;", "reflect_about_uniform")

    def reset(self):
        self.cp.copyto(self.state, self.uniform)
        self.rounds = 0

    def mark(self):
        # A controlled Z multiplies its selected tensor slice by -1. Slices
        # come from individual quantum gates, independently of any outcomes.
        for controls in self.indices:
            self.tensor[controls] *= -1

    def amplify(self, rounds):
        if rounds < 0 or self.rounds+rounds > 256:
            raise ValueError("Use at most 256 coherent rounds between preparations")
        for _ in range(rounds):
            self.mark()
            projection = self.contraction.contract(release_workspace=False)
            self.reflect(self.state, self.uniform, projection, self.state)
        self.rounds += rounds

    def read(self):
        if self.state.device.id != 0:
            raise RuntimeError("Expected the full CUDA state tensor on device 0")
        return self.cp.asnumpy(self.state)

    def sample_flag(self, shots, seed):
        """Apply the reversible predicate to a new flag and sample its Born marginal."""
        if not 1 <= shots <= 65536:
            raise ValueError("Shot count exceeds the sampling guard")
        cp = self.cp
        flagged = cp.zeros((2,)+(2,)*self.width, dtype=cp.complex128, order="F")
        flagged[0] = self.tensor
        for controls in self.indices:
            zero, one = (0, *controls), (1, *controls)
            saved = flagged[zero].copy()
            flagged[zero] = flagged[one]
            flagged[one] = saved
        zero_weight = float(cp.vdot(flagged[0], flagged[0]).real.item())
        one_weight = float(cp.vdot(flagged[1], flagged[1]).real.item())
        norm = zero_weight+one_weight
        if abs(norm-1) > 1e-9:
            raise RuntimeError("The reversible readout failed state normalization")
        probability = one_weight/norm
        uniforms = cp.asarray(np.random.default_rng(seed).random(shots))
        outcomes = uniforms < probability
        return probability, cp.asnumpy(outcomes), norm

    def sample_candidates(self, shots, seed):
        if not 1 <= shots <= 65536:
            raise ValueError("Shot count exceeds the sampling guard")
        cp = self.cp
        cumulative = cp.cumsum(cp.square(cp.abs(self.state)))
        draws = cp.asarray(np.random.default_rng(seed).random(shots))*cumulative[-1]
        return cp.asnumpy(cp.searchsorted(cumulative, draws, side="right"))


@contextmanager
def product_search(oracle, memory_bytes):
    """Prepare the uniform quantum state and retain the diffusion path between rounds."""
    import cupy as cp
    import cuquantum
    from cuquantum.tensornet import Network, NetworkOptions

    memory_bytes = min(memory_bytes, 4*1024**3)
    if 160*(1 << oracle.width) > memory_bytes:
        raise ValueError("Boundary-state and readout memory guard exceeded")
    with cp.cuda.Device(0):
        pool = cp.cuda.MemoryPool()
        pool.set_limit(size=memory_bytes)
        with cp.cuda.using_allocator(pool.malloc):
            start = perf_counter()
            single = cp.asarray(HGate().to_matrix()[:, 0], dtype=cp.complex128)
            uniform = single
            for _ in range(oracle.width-1):
                uniform = cp.kron(single, uniform)
            state = uniform.copy()
            bra = uniform.conj()
            cp.cuda.Device().synchronize()
            preparation = perf_counter()-start
            start = perf_counter()
            with Network("i,i->", bra, state, options=NetworkOptions(device_id=0, memory_limit=memory_bytes)) as path:
                _, info = path.contract_path(optimize={"samples": 1})
                metadata = dict(device="GPU", cuda_device=0, cuquantum=cuquantum.__version__,
                                preparation_s=preparation, planning_s=perf_counter()-start,
                                contraction_flops=info.opt_cost, contraction_slices=info.num_slices,
                                pool_before_execution_bytes=pool.total_bytes())
                try:
                    yield ProductSearch(cp, oracle, state, uniform, path, pool), metadata
                finally:
                    metadata["pool_reserved_bytes"] = pool.total_bytes()
