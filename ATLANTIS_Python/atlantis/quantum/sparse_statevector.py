"""Exact GPU statevector execution for a Hadamard prefix and monomial gates.

The support is an array of quantum basis indices paired with complex amplitudes.
A monomial unitary permutes the indices and multiplies amplitudes by phases.
No gate in the suffix can create a collision between distinct basis indices.
"""
from dataclasses import dataclass
from math import ceil, pi, sqrt
from time import perf_counter

import numpy as np
from qiskit.circuit import ControlledGate
from qiskit.circuit.library import HGate, PhaseGate, SGate, SdgGate, TGate, TdgGate, XGate, ZGate


MIB = 1 << 20
MAX_WIRES = 512
MAX_VISITS = 1 << 30
PHASES = {"z": pi, "s": pi/2, "sdg": -pi/2, "t": pi/4, "tdg": -pi/4}


@dataclass(frozen=True)
class SparseProgram:
    width: int
    preparation: tuple
    controls: np.ndarray
    required: np.ndarray
    words: np.ndarray
    masks: np.ndarray
    phases: np.ndarray
    global_phase: float

    @property
    def support(self):
        return 1 << len(self.preparation)

    @property
    def index_words(self):
        return ceil(self.width/64)

    @property
    def estimated_bytes(self):
        gate_bytes = sum(x.nbytes for x in (self.controls, self.required, self.words, self.masks, self.phases))
        return 4*self.support*(8*self.index_words+16)+gate_bytes


def sparse_program(circuit):
    """Validate the complete unitary before allocating a device state."""
    if circuit.num_clbits or not 1 <= circuit.num_qubits <= MAX_WIRES:
        raise ValueError("Sparse statevector requires a unitary circuit of 1 to 512 wires")
    words = ceil(circuit.num_qubits/64)
    initial, controls, required, targets, masks, phases = [], [], [], [], [], []
    for item in circuit.data:
        gate = item.operation
        wires = tuple(circuit.find_bit(qubit).index for qubit in item.qubits)
        if isinstance(gate, HGate):
            if targets or wires[0] in initial:
                raise ValueError("Sparse statevector admits distinct Hadamards only in the preparation prefix")
            initial.append(wires[0])
            continue
        mask, value = [0]*words, [0]*words
        target = wires[-1] if wires else None
        if isinstance(gate, XGate):
            angle = 0.
        elif isinstance(gate, ControlledGate) and isinstance(gate.base_gate, XGate):
            angle = 0.
            for j, wire in enumerate(wires[:-1]):
                word, bit = divmod(wire, 64)
                mask[word] |= 1 << bit
                if int(gate.ctrl_state) & (1 << j):
                    value[word] |= 1 << bit
        elif isinstance(gate, (ZGate, SGate, SdgGate, TGate, TdgGate, PhaseGate)):
            angle = float(gate.params[0]) if isinstance(gate, PhaseGate) else PHASES[gate.name]
        else:
            raise ValueError(f"Unsupported sparse-state gate {gate.name}")
        word, bit = divmod(target, 64)
        controls.append(mask)
        required.append(value)
        targets.append(word if angle == 0 and not isinstance(gate, PhaseGate) else -1-word)
        masks.append(1 << bit)
        phases.append((np.cos(angle), np.sin(angle)))
    return SparseProgram(circuit.num_qubits, tuple(initial),
        np.array(controls, dtype=np.uint64).reshape(-1, words),
        np.array(required, dtype=np.uint64).reshape(-1, words),
        np.array(targets, dtype=np.int32), np.array(masks, dtype=np.uint64),
        np.array(phases, dtype=np.float64).reshape(-1, 2), float(circuit.global_phase))


KERNEL = r"""
extern "C" __global__
void evolve(unsigned long long *indices, double *amplitudes,
            const int *initial, int initial_count, int words,
            const unsigned long long *controls, const unsigned long long *required,
            const int *targets, const unsigned long long *masks, const double *phases,
            int gates, unsigned int count, double re, double im) {
    unsigned int label = blockIdx.x * blockDim.x + threadIdx.x;
    if (label >= count) return;
    unsigned long long index[8] = {};
    for (int j=0; j<initial_count; ++j) {
        int wire = initial[j];
        if ((label >> j) & 1U) index[wire/64] |= 1ULL << (wire%64);
    }
    for (int gate=0; gate<gates; ++gate) {
        int word = targets[gate];
        if (word >= 0) {
            bool enabled = true;
            for (int w=0; w<words; ++w)
                enabled &= (index[w] & controls[gate*words+w]) == required[gate*words+w];
            if (enabled) index[word] ^= masks[gate];
        } else if (index[-1-word] & masks[gate]) {
            double c = phases[2*gate], s = phases[2*gate+1];
            double next = re*c-im*s;
            im = im*c+re*s;
            re = next;
        }
    }
    for (int w=0; w<words; ++w) indices[label*words+w] = index[w];
    amplitudes[2*label] = re;
    amplitudes[2*label+1] = im;
}
"""


def admit_sparse(program, memory_mib):
    if not 1 <= memory_mib <= 4096:
        raise ValueError("GPU working memory must be between 1 and 4096 MiB")
    if program.support >= 1 << 31 or program.estimated_bytes > memory_mib*MIB:
        raise ValueError(f"Sparse statevector requires an estimated {program.estimated_bytes} bytes")
    if program.support*max(1, len(program.words)) > MAX_VISITS:
        raise ValueError("Sparse statevector exceeds the bounded gate/application work limit")


def run_sparse(program, memory_mib=4096, *, repeats=2, shots=0, seed=19):
    """Apply all gates on CUDA and return the terminal sparse vector and optional samples."""
    import cupy as cp

    admit_sparse(program, memory_mib)
    if not 1 <= repeats <= 3 or not 0 <= shots <= 4096:
        raise ValueError("Use one to three repeats and up to 4096 terminal samples")
    started = perf_counter()
    with cp.cuda.Device(0):
        pool = cp.cuda.MemoryPool()
        pool.set_limit(size=memory_mib*MIB)
        with cp.cuda.using_allocator(pool.malloc):
            kernel = cp.RawKernel(KERNEL, "evolve")
            indices = cp.empty((program.support, program.index_words), dtype=cp.uint64)
            amplitudes = cp.empty(program.support, dtype=cp.complex128)
            initial = cp.asarray(program.preparation, dtype=cp.int32)
            controls, required, targets, masks, phases = map(cp.asarray,
                (program.controls, program.required, program.words, program.masks, program.phases))
            phase = complex(np.cos(program.global_phase), np.sin(program.global_phase))/sqrt(program.support)
            cp.cuda.get_current_stream().synchronize()
            setup = perf_counter()-started
            timings = []
            for _ in range(repeats):
                start = perf_counter()
                kernel(((program.support+127)//128,), (128,), (
                    indices, amplitudes, initial, np.int32(len(program.preparation)),
                    np.int32(program.index_words), controls, required, targets, masks, phases,
                    np.int32(len(program.words)), np.uint32(program.support),
                    np.float64(phase.real), np.float64(phase.imag),
                ))
                cp.cuda.get_current_stream().synchronize()
                timings.append(perf_counter()-start)
            norm = float(cp.vdot(amplitudes, amplitudes).real.item())
            sample = []
            if shots:
                cumulative = cp.cumsum(cp.abs(amplitudes)**2)
                uniforms = cp.asarray(np.random.default_rng(seed).random(shots))
                labels = cp.searchsorted(cumulative, uniforms*cumulative[-1], side="right")
                sample = cp.asnumpy(labels).tolist()
            start = perf_counter()
            result = cp.asnumpy(indices), cp.asnumpy(amplitudes)
            readback = perf_counter()-start
            reserved = pool.total_bytes()
    return *result, dict(device="GPU", device_id=0, method="exact sparse statevector",
                         support=program.support, index_words=program.index_words,
                         memory_estimate_bytes=program.estimated_bytes, pool_reserved_bytes=reserved,
                         norm=norm, terminal_sample_indices=sample, preparation_seconds=setup,
                         gate_execution_seconds=timings, readback_seconds=readback)
