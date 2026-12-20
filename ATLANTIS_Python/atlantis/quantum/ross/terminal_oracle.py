"""Opt-in initial-state phase predicates for frozen-set basin discovery."""
from math import pi
from time import perf_counter

import numpy as np
from qiskit import QuantumCircuit

from ...bnet import BnetRule
from ...coverage import verify_proposals
from ...feedback import BudgetExceeded
from ..adapter import QuantumNetwork
from .circuits import phase_basis_state
from .factored import _emit_terms
from .general_period import trajectory_writer, update_plan
from .reduced_trace import Work


def domain(network, known):
    """Fix the candidate law and independently check all supplied cycle rows."""
    if network.metadata.get("threshold_groups"):
        raise ValueError("Coherent terminal pilot requires an unrestricted Boolean law")
    network.require_resolved_rules()
    held = {network.index(name): value for name,value in network.clamped.items()}
    if any(network.index(name) not in held for name in network.metadata.get("external_inputs", ())):
        raise ValueError("All external inputs need an explicit fixed condition")
    active = tuple(i for i in range(network.n) if i not in held)
    if not 1 <= len(active) <= 16:
        raise ValueError("Pilot admits 1–16 independent Boolean input wires")
    verified,rejected = verify_proposals(network,known)
    if rejected:
        raise ValueError("Frozen set contains a cycle that failed original-rule replay")
    states = {tuple(int(row[i]) for i in active) for cycle in known for row in cycle}
    if len(states)>64:
        raise ValueError("Frozen set exceeds the bounded 64-state membership list")
    return active,held,states,verified


class Products(Work):
    def multiply(self,a,b):
        self.products += len(a)*len(b)
        if self.products > self.max_products:
            raise BudgetExceeded("Terminal composition product budget exceeded")
        result=set()
        for left in a:
            for right in b:
                term=left | right
                if term in result:
                    result.remove(term)
                else:
                    result.add(term)
        return self.check(result)


def symbolic_terminal(network, horizon, known, *, return_lag=None):
    """Compose terminal exclusion or exclusion plus an exact periodic return witness."""
    if not 1 <= horizon <= 16 or (return_lag is not None and not 1 <= return_lag <= 4):
        raise ValueError("Terminal composition exceeds the horizon or return-lag guard")
    started=perf_counter()
    active,held,known_states,verified=domain(network,list(known))
    work=Products()
    n=len(active)
    indices={g:j for j,g in enumerate(active)}
    rules=[]
    standard=None
    for gene in active:
        rule=network.rules[gene] if network.rules is not None else None
        if isinstance(rule,BnetRule):
            inputs=rule.sources
            terms=rule.anf(fixed=held,max_products=150000)
        else:
            if standard is None:
                standard=QuantumNetwork(network)
            item=standard.rules[gene]
            inputs=item.inputs
            terms=item.anf_terms
        rules.append(tuple(tuple(indices[g] for j,g in enumerate(inputs) if term & (1<<j))
                           for term in terms))

    one=frozenset({0})
    vector=tuple(frozenset({1<<j}) for j in range(n))
    def step(snapshot):
        output=[]
        for terms in rules:
            value=frozenset()
            for monomial in terms:
                product=one
                for j in monomial:
                    product=work.multiply(product,snapshot[j])
                    if not product:
                        break
                value=work.check(value ^ product)
            output.append(value)
        return tuple(output)

    for _ in range(horizon):
        vector=step(vector)
    terminal=vector
    marker=one
    # Distinct terminal states are disjoint indicator events.
    for target in sorted(known_states):
        indicator=one
        for predicted,bit in zip(terminal,target,strict=True):
            indicator=work.multiply(indicator,predicted if bit else predicted ^ one)
            if not indicator:
                break
        marker=work.check(marker ^ indicator)
    if return_lag is not None:
        for _ in range(return_lag):
            vector=step(vector)
        for a,b in zip(terminal,vector,strict=True):
            marker=work.multiply(marker,one ^ a ^ b)
    wires=dict(enumerate(range(n)))
    operations=[frozenset(j for j in range(n) if term & (1<<j)) for term in sorted(marker)]
    phase=QuantumCircuit(n+1,name="symbolic_terminal")
    toggles=phase.copy_empty_like()
    _emit_terms(toggles,operations,wires,n)
    phase.compose(toggles,inplace=True)
    phase.z(n)
    phase.compose(toggles.inverse(),inplace=True)
    return phase,dict(search_wires=n,total_wires=n+1,independent_law="uniform_unrestricted_boolean",
        predicate="terminal" if return_lag is None else "terminal_and_return",
        horizon=horizon,return_lag=return_lag,marked_polynomial_terms=len(marker),
        predicate_support=len(set().union(*operations)) if operations else 0,
        symbolic_products=work.products, largest_intermediate=work.max_seen,
        live_reversible_updates=0,frozen_cycles=verified,construction_s=perf_counter()-started)


def checkpoint_terminal(network,horizon,known,*,max_wires=26):
    """Compute F^H, phase terminal exclusion, and reverse the clean writer."""
    if not 1 <= horizon <= 16:
        raise ValueError("Checkpoint horizon exceeds the pilot guard")
    started=perf_counter()
    active,_,known_states,verified=domain(network,list(known))
    n=len(active)
    levels=(horizon-1).bit_length()
    if n*(2+levels)+1 > max_wires:
        raise ValueError("Checkpoint working width exceeds dense pilot")
    dynamic,writers,scratch=update_plan(network,"adaptive")
    assert dynamic==active
    width=n*(2+levels)+scratch+1
    if width>max_wires:
        raise ValueError("Checkpoint plus adaptive rule scratch exceeds dense pilot")
    trajectory=QuantumCircuit(width,name="terminal_checkpoint")
    states=[tuple(range(i*n,(i+1)*n)) for i in range(2+levels)]
    rule_scratch=list(range(n*(2+levels),width-1))
    writer=trajectory_writer(dynamic,writers,rule_scratch)
    writer(trajectory,states[0],states[1],states[2:],horizon)
    circuit=trajectory.copy_empty_like()
    circuit.compose(trajectory,inplace=True)
    # Phase all terminal states through a clean flag, then cancel known rows.
    circuit.x(width-1)
    circuit.z(width-1)
    circuit.x(width-1)
    for bits in sorted(known_states):
        phase_basis_state(circuit,list(states[1]),"".join(map(str,bits)),pi)
    circuit.compose(trajectory.inverse(),inplace=True)
    def calls(t):
        if t==1:
            return 1
        return 2*calls(t//2)+calls(t-t//2)
    return circuit,dict(search_wires=n,total_wires=width,predicate="terminal_checkpoint",
                        horizon=horizon,live_reversible_updates=2*calls(horizon),
                        frozen_cycles=verified,construction_s=perf_counter()-started)
