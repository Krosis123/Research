"""Research-only mixed-canonical MPS evolution of line-routed u/cx circuits."""
import math
from time import perf_counter

import numpy as np


class BudgetExceeded(ValueError):
    pass


def simulate(circuit, modes, *, policy, budget, cap, cutoff=1e-6, xp=np):
    """Return a marginal and diagnostics. Modes are MSB first."""
    if policy not in {'adaptive', 'fixed_cap', 'threshold', 'exact'}:
        raise ValueError('Unknown compression policy')
    if not 0 <= budget <= 1 or cap < 1 or not 0 <= cutoff < 1:
        raise ValueError('Invalid compression controls')
    n = circuit.num_qubits
    tensors = [xp.array([1, 0], dtype=xp.complex128).reshape(1, 2, 1) for _ in range(n)]
    center = 0
    splits = circuit.count_ops().get('cx', 0)
    spent = 0.
    history = []
    started = perf_counter()
    for item in circuit.data:
        wires = [circuit.find_bit(q).index for q in item.qubits]
        gate = xp.asarray(item.operation.to_matrix())
        if len(wires) == 1:
            q = wires[0]
            tensors[q] = xp.einsum('ij,ajb->aib', gate, tensors[q])
            continue
        left, right = sorted(wires)
        if item.operation.name != 'cx' or right != left + 1:
            raise ValueError('Expected line-routed cx')
        while center < left:
            a = tensors[center]
            q, r = xp.linalg.qr(a.reshape(-1, a.shape[2]))
            tensors[center] = q.reshape(a.shape[0], 2, -1)
            center += 1
            tensors[center] = xp.tensordot(r, tensors[center], axes=1)
        while center > right:
            a = tensors[center]
            q, r = xp.linalg.qr(a.reshape(a.shape[0], -1).T)
            tensors[center] = q.T.reshape(-1, 2, a.shape[2])
            center -= 1
            tensors[center] = xp.tensordot(tensors[center], r.T, axes=1)
        theta = xp.tensordot(tensors[left], tensors[right], axes=1)
        gate = gate.reshape(2, 2, 2, 2)
        if wires[0] == left:  # Qiskit gate matrices put operand zero last.
            gate = gate.transpose(1, 0, 3, 2)
        theta = xp.einsum('ijxy,axyb->aijb', gate, theta)
        u, s, vh = xp.linalg.svd(theta.reshape(theta.shape[0]*2, -1), full_matrices=False)
        values = np.asarray(s if xp is np else s.get())
        weights = values**2
        norm = weights.sum()
        if not np.isfinite(norm) or abs(norm-1) > 1e-8:
            raise ArithmeticError('Mixed-canonical norm check failed')
        tails = np.r_[np.cumsum(weights[:0:-1])[::-1], 0.] / norm
        if policy == 'adaptive':
            limit = ((budget-spent)/(splits-len(history)))**2
        else:
            limit = cutoff if policy == 'threshold' else 0.
        rank = int(np.flatnonzero(tails <= limit)[0])+1
        if policy == 'fixed_cap':
            rank = min(rank, cap)
        elif rank > cap:
            raise BudgetExceeded(f'{policy} requires rank {rank} at split {len(history)+1}, cap {cap}')
        delta = float(tails[rank-1])
        spent += math.sqrt(delta)
        history.append((rank, delta, float(norm-1)))
        scale = math.sqrt(float(weights[:rank].sum()))
        tensors[left] = u[:, :rank].reshape(theta.shape[0], 2, rank)
        tensors[right] = ((s[:rank]/scale)[:, None]*vh[:rank]).reshape(rank, 2, theta.shape[-1])
        center = right

    probabilities = []
    for label in range(2**len(modes)):
        fixed = {wire: (label >> i) & 1 for i, wire in enumerate(reversed(modes))}
        env = xp.ones((1, 1), dtype=xp.complex128)
        for wire, a in enumerate(tensors):
            if wire in fixed:
                a = a[:, fixed[wire]:fixed[wire]+1, :]
            env = xp.einsum('ab,aic,bid->cd', env, a.conj(), a, optimize=True)
        probabilities.append(float(env.real.item()))
    if abs(sum(probabilities)-1) > 1e-8:
        raise ArithmeticError('Marginal normalization failed')
    bound = min(1., spent)
    return probabilities, dict(seconds=perf_counter()-started, splits=len(history),
        peak_rank=max((h[0] for h in history), default=1), trace_bound_estimate=bound,
        within_truncation_budget=bound <= budget, history=history)
