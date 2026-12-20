"""Small exact-period CNF and independent RUP proof checking."""
from hashlib import sha256
from time import perf_counter

import numpy as np

from tools.phase11a_reference import divisors


def residual_cnf(table, period, cycles):
    """Encode original transitions and block rotations of replayed witnesses."""
    genes = table.dynamic
    n = len(genes)
    image = table.states[table.successor]
    switch = np.arange(len(table.states))
    clauses = []

    def variable(phase, position):
        return phase*n + position + 1

    for j, gene in enumerate(genes):
        support = [i for i in range(n) if np.any(image[:,gene] != image[switch ^ (1<<i),gene])]
        for pattern in range(1 << len(support)):
            label = sum(((pattern >> i)&1) << k for i,k in enumerate(support))
            output = 1 if image[label,gene] else -1
            for t in range(period):
                old = (t-1) % period
                mismatch = [-variable(old,k) if (pattern >> i)&1 else variable(old,k)
                            for i,k in enumerate(support)]
                clauses.append([*mismatch, output*variable(t,j)])
    count = period*n
    for d in divisors(period)[:-1]:
        differences = []
        for i in range(n):
            a,b = variable(0,i),variable(d,i)
            count += 1
            z = count
            clauses.extend(([a,b,-z],[-a,-b,-z],[a,-b,z],[-a,b,z]))
            differences.append(z)
        clauses.append(differences)
    for cycle in sorted(cycles):
        for shift in range(period):
            clauses.append([-variable(t,i) if cycle[(t+shift)%period][gene] else variable(t,i)
                            for t in range(period) for i,gene in enumerate(genes)])
    return clauses,count


def dimacs(clauses, variables):
    return f"p cnf {variables} {len(clauses)}\n" + "".join(
        " ".join(map(str,(*clause,0)))+"\n" for clause in clauses)


def rup(clause, clauses, deadline):
    assignment = {-x for x in clause}
    if any(-x in assignment for x in assignment):
        return True
    while True:
        if perf_counter() > deadline:
            raise TimeoutError("Independent proof check deadline")
        progress = False
        for prior in clauses:
            if any(x in assignment for x in prior):
                continue
            pending = [x for x in prior if -x not in assignment]
            if not pending:
                return True
            if len(pending)==1:
                assignment.add(pending[0])
                progress = True
        if not progress:
            return False


def verify_proof(clauses, lines, *, seconds=5):
    """Check every addition by reverse unit propagation and require conflict."""
    database = [tuple(dict.fromkeys(clause)) for clause in clauses]
    deadline = perf_counter()+seconds
    additions = 0
    for line in lines:
        # Ignoring deletions retains entailed clauses and preserves soundness.
        if line.startswith("d "):
            continue
        tokens = [int(lit) for lit in line.split()]
        if not tokens or tokens[-1] != 0 or 0 in tokens[:-1]:
            raise ValueError("Invalid proof line")
        clause = tuple(dict.fromkeys(tokens[:-1]))
        if not rup(clause,database,deadline):
            raise ValueError("Proof addition is not RUP")
        additions += 1
        if not clause:
            return additions
        database.append(clause)
    raise ValueError("No terminal empty clause")


def propagate(assignment, clauses, deadline):
    assignment = set(assignment)
    if any(-x in assignment for x in assignment):
        return None
    while True:
        if perf_counter() > deadline:
            raise TimeoutError("Unit propagation deadline")
        progress = False
        for clause in clauses:
            if any(x in assignment for x in clause):
                continue
            pending = [x for x in clause if -x not in assignment]
            if not pending:
                return None
            if len(pending) == 1:
                assignment.add(pending[0])
                progress = True
        if not progress:
            return assignment


def generate_proof(clauses, *, seconds=3, limit=2000):
    """Bounded DPLL proof producer. Each failed branch yields a RUP clause."""
    database = [tuple(dict.fromkeys(clause)) for clause in clauses]
    deadline = perf_counter()+seconds
    lines = []

    def refute(assumptions):
        if len(lines)>=limit or len(assumptions)>=96:
            raise OverflowError("Proof length or decision depth guard")
        assignment = propagate(assumptions,database,deadline)
        if assignment is not None:
            # A variable in any unresolved clause advances a deterministic
            # branching order. A satisfied formula has a residual model.
            choose = next((lit for clause in database if not any(x in assignment for x in clause)
                           for lit in clause if lit not in assignment and -lit not in assignment),None)
            if choose is None:
                raise AssertionError("A blocked residual model remains")
            refute((*assumptions,choose))
            refute((*assumptions,-choose))
        learned = tuple(-lit for lit in assumptions)
        database.append(learned)
        lines.append(" ".join(map(str,(*learned,0))))

    refute(())
    return lines


def certify(table, period, cycles):
    clauses, variables = residual_cnf(table,period,cycles)
    digest = sha256(dimacs(clauses,variables).encode()).hexdigest()
    record = dict(cnf_variables=variables,cnf_clauses=len(clauses),cnf_sha256=digest)
    if len(clauses)>10000:
        return dict(record,status="cnf_guard")
    began = perf_counter()
    try:
        lines=generate_proof(clauses)
    except (OverflowError,TimeoutError) as error:
        return dict(record,status="producer_guard",reason=str(error),seconds=perf_counter()-began)
    producer_s=perf_counter()-began
    try:
        additions=verify_proof(clauses,lines)
    except TimeoutError:
        return dict(record,status="verifier_timeout",seconds=perf_counter()-began)
    return dict(record,status="rup_verified",proof_lines=lines,additions=additions,
                producer_s=producer_s,seconds=perf_counter()-began)
