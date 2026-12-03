"""Opt-in exact elimination and coherent checking of periodic feedback traces."""
from dataclasses import dataclass
from time import perf_counter

import numpy as np
from qiskit import QuantumCircuit

from ...feedback import BudgetExceeded, canonical_cycle, maximal_divisors, residual_polynomials
from .factored import _emit_terms
from .general_period import _phase


class Work:
    def __init__(self, max_products=500_000, max_terms=4096):
        self.max_products = max_products
        self.max_terms = max_terms
        self.products = 0
        self.max_seen = 0

    def check(self, row):
        self.max_seen = max(self.max_seen, len(row))
        if len(row) > self.max_terms:
            raise BudgetExceeded("Reduction intermediate term cap exceeded")
        return frozenset(row)

    def substitute(self, row, bit, rhs):
        terms = {term ^ bit for term in row if term & bit}
        if not terms:
            return row
        self.products += len(terms)*len(rhs)
        if self.products > self.max_products:
            raise BudgetExceeded("Reduction substitution product cap exceeded")
        out = {term for term in row if not term & bit}
        for left in terms:
            for right in rhs:
                term = left | right
                if term in out:
                    out.remove(term)
                else:
                    out.add(term)
        return self.check(out)


def xor_basis(rows, work):
    """Gaussian row operations on monomial columns preserve simultaneous zeros."""
    pivots = {}
    for raw in rows:
        row = work.check(raw)
        while row:
            lead = max(row, key=lambda m: (m.bit_count(),m))
            if lead not in pivots:
                if row == {0}:
                    return (frozenset({0}),)
                pivots[lead] = row
                break
            row = work.check(row ^ pivots[lead])
    return tuple(pivots.values())


@dataclass(frozen=True)
class Substitutions:
    original_width: int
    free: tuple
    definitions: tuple
    residuals: tuple

    def project(self, trace):
        return sum(bool(trace & (1 << j)) << i for i,j in enumerate(self.free))

    def expand(self, label):
        if not 0 <= label < 1 << len(self.free):
            raise ValueError("Outside the independent search register")
        trace = sum(bool(label & (1 << i)) << j for i,j in enumerate(self.free))
        for bit,rhs in reversed(self.definitions):
            if sum(trace & monomial == monomial for monomial in rhs) % 2:
                trace |= bit
        return trace


def eliminate(rows, width, work):
    if not 0 <= width <= 160:
        raise ValueError("Reduction requires at most 160 original variables")
    if any(m < 0 or m >> width for row in rows for m in row):
        raise ValueError("Monomial references a variable outside the reduction")
    active = set(range(width))
    definitions = []
    equations = xor_basis(rows,work)
    while equations and equations != (frozenset({0}),):
        candidates = []
        for index,row in enumerate(equations):
            nonlinear = 0
            for term in row:
                if term.bit_count() > 1:
                    nonlinear |= term
            for bit in row:
                if bit.bit_count() == 1 and not bit & nonlinear:
                    candidates.append(((len(row),-bit),index,bit))
        if not candidates:
            break
        _,index,bit = min(candidates)
        rhs = equations[index] ^ {bit}
        definitions.append((bit,rhs))
        active.remove(bit.bit_length()-1)
        equations = xor_basis(
            (work.substitute(row,bit,rhs) for i,row in enumerate(equations) if i != index),work)
    return Substitutions(width,tuple(sorted(active)),tuple(definitions),tuple(equations))


def _restrict(row, replacements, work):
    # Each chosen definition refers only to coordinates still alive at that step.
    for bit,rhs in replacements:
        row = work.substitute(row,bit,rhs)
    return row


def _remap(row, free):
    return tuple(frozenset(i for i,j in enumerate(free) if monomial & (1 << j))
                 for monomial in sorted(row))


@dataclass(frozen=True)
class ReducedTrace:
    plan: object
    period: int
    system: Substitutions
    inequalities: tuple
    empty: bool
    profile: dict

    @property
    def width(self):
        return len(self.system.free)

    def verify(self, label):
        trace = self.system.expand(label)
        k = len(self.plan.feedback)
        rows = np.array([(trace >> i)&1 for i in range(k*self.period)],dtype=np.uint8)
        rows = self.plan.extend(rows.reshape(1,self.period,k))[0]
        if not np.array_equal(self.plan.network.step(rows.copy()),np.roll(rows,-1,axis=0)):
            return None,self.period
        if len({row.tobytes() for row in rows}) != self.period:
            return None,self.period
        frames = rows[:,self.plan.feedback]
        rotations = []
        for shift in range(self.period):
            full = sum(int(value)<<i for i,value in enumerate(np.roll(frames,shift,axis=0).ravel()))
            projected = self.system.project(full)
            if self.system.expand(projected) != full:
                raise AssertionError("Rotated witness did not survive the bijection")
            rotations.append(projected)
        return (canonical_cycle(rows),tuple(sorted(set(rotations)))),self.period


def reduce_trace(plan, period, *, max_products=500_000, max_terms=4096):
    """Eliminate equations without using witnesses or a marked-state list."""
    started = perf_counter()
    k = len(plan.feedback)
    divisors = maximal_divisors(period)
    n = k*period
    if not 1 <= n <= 160:
        raise ValueError("Original trace exceeds the bounded 1–160-bit symbolic envelope")
    equations,products = residual_polynomials(plan,period)
    work = Work(max_products,max_terms)
    system = eliminate(equations,n,work)
    empty = frozenset({0}) in system.residuals
    inequalities = []
    if not empty:
        for d in divisors:
            lag = k*d
            differences = (frozenset({1<<i,1<<(i-lag)}) for i in range(lag,n))
            comparison = xor_basis((_restrict(row,system.definitions,work) for row in differences),work)
            if not comparison:
                empty = True
                break
            if comparison != (frozenset({0}),):
                inequalities.append(comparison)
    kinds = {"constant":0,"affine":0,"functional":0}
    for _,rhs in system.definitions:
        degree = max((m.bit_count() for m in rhs),default=0)
        kinds["constant" if degree==0 else "affine" if degree==1 else "functional"] += 1
    profile = dict(original_trace_bits=n,search_wires=len(system.free),eliminated=len(system.definitions),
                   elimination_kinds=kinds,residual_terms=sum(map(len,system.residuals)),
                   excluded_divisors=list(divisors), divisors_requiring_flags=len(inequalities),
                   comparison_terms=sum(len(row) for g in inequalities for row in g),
                   residual_products=products,substitution_products=work.products,
                   largest_intermediate=work.max_seen,definitions_terms=sum(len(rhs) for _,rhs in system.definitions),
                   preprocessing_s=perf_counter()-started,empty=empty)
    return ReducedTrace(plan,period,system,tuple(inequalities),empty,profile)


def reduced_phase(reduction, *, block=4):
    """Build a clean verifier over exactly the independent coordinates."""
    n = reduction.width
    if not 1 <= n <= 24 or not 1 <= block <= 4:
        raise ValueError("Reduced circuit requires 1–24 independent bits and block size 1–4")
    if reduction.empty:
        return lambda excluded=(): QuantumCircuit(n,name="empty_reduced_trace"), dict(
            reduction.profile,total_wires=n,ancilla_wires=0)
    consistency = [_remap(row,reduction.system.free) for row in reduction.system.residuals]
    inequalities = [[_remap(row,reduction.system.free) for row in group]
                    for group in reduction.inequalities]
    groups = [consistency,*inequalities]
    scratch = max((min(block,len(g)) for g in groups),default=0)
    residual_count = (len(consistency)+block-1)//block
    bank_size = max(((len(g)+block-1)//block for g in inequalities),default=0)
    ones = list(range(n+scratch,n+scratch+residual_count))
    bank = list(range(n+scratch+residual_count,n+scratch+residual_count+bank_size))
    offset = n+scratch+residual_count+bank_size
    zeros = list(range(offset,offset+len(inequalities)))
    width = offset+len(zeros)
    constant_marker = not ones and not zeros
    if constant_marker:
        ones = [width]
        width += 1
    if width > 64 or sum(len(row) for group in groups for row in group)>18_000:
        raise BudgetExceeded("Reduced circuit width or raw term cap exceeded")
    compute = QuantumCircuit(width,name="structurally_reduced_trace")
    wires = dict(enumerate(range(n)))

    def all_zero(circuit, rows, flags):
        for start,flag in zip(range(0,len(rows),block), flags, strict=True):
            chunk = rows[start:start+block]
            local = circuit.copy_empty_like()
            scratch_wires = list(range(n,n+len(chunk)))
            for poly,target in zip(chunk,scratch_wires,strict=True):
                _emit_terms(local,poly,wires,target)
            circuit.compose(local,inplace=True)
            circuit.x(scratch_wires)
            circuit.mcx(scratch_wires,flag)
            circuit.x(scratch_wires)
            circuit.compose(local.inverse(),inplace=True)

    if constant_marker:
        compute.x(ones[0])
    else:
        all_zero(compute,consistency,ones)
    for rows,flag in zip(inequalities,zeros,strict=True):
        comparison = compute.copy_empty_like()
        active = bank[:(len(rows)+block-1)//block]
        all_zero(comparison,rows,active)
        compute.compose(comparison,inplace=True)
        compute.mcx(active,flag)
        compute.compose(comparison.inverse(),inplace=True)
    return (lambda excluded=(): _phase(compute,n,ones,zeros,excluded),
            dict(reduction.profile,total_wires=width,ancilla_wires=width-n))


def probability_admission(probability, *, reference=None, certified_total_variation=None, fraction=.25):
    """Screen a single event using exact error or a certified TV upper bound."""
    if not 0 < fraction < 1 or not 0 <= probability <= 1:
        raise ValueError("Invalid event probability or error fraction")
    if reference is not None and not 0 <= reference <= 1:
        raise ValueError("Invalid exact reference")
    if certified_total_variation is not None and not 0 <= certified_total_variation <= 1:
        raise ValueError("Invalid total variation bound")
    error = (abs(probability-reference) if reference is not None else certified_total_variation)
    lower = (reference if reference is not None else max(0.,probability-error) if error is not None else 0.)
    return dict(accepted=error is not None and (error == 0 or error <= fraction*lower),
                error_bound=error,reference_or_lower_bound=lower,fraction=fraction,
                evidence="exact_event" if reference is not None else
                         "certified_tv" if certified_total_variation is not None else "none")
