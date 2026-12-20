"""Compile a Boolean predicate into exact mixed-polarity product phase gates."""
from dataclasses import dataclass
from math import pi

from qiskit import QuantumCircuit
from qiskit.synthesis import synth_mcx_1_clean_kg24


ONE = frozenset({(0, 0)})


def _complement(terms):
    if len(terms) == 1:
        (positive, negative), = terms
        if (positive | negative).bit_count() == 1:
            return frozenset({(negative, positive)})
    return ONE ^ terms


def product_gates(rule, *, max_terms=4096, max_products=250000):
    """Lower a shared expression by symbolic XOR-of-products identities.

    A product contains two disjoint bit masks, one for each literal polarity.
    No assignments or function values enter synthesis.
    """
    forms = []
    work = 0

    def multiply(left, right):
        nonlocal work
        work += len(left)*len(right)
        if work > max_products:
            raise ValueError("Symbolic product multiplication exceeded its guard")
        result = set()
        for a, b in left:
            for c, d in right:
                if not (a & d or b & c):
                    term = (a | c, b | d)
                    if term in result:
                        result.remove(term)
                    else:
                        result.add(term)
        return frozenset(result)

    for operator, lhs, *tail in rule.instructions:
        if operator == "constant":
            result = ONE if lhs else frozenset()
        elif operator == "input":
            result = frozenset({(1 << lhs, 0)})
        elif operator == "!":
            result = _complement(forms[lhs])
        else:
            a, b = forms[lhs], forms[tail[0]]
            if operator == "&":
                result = multiply(a, b)
            elif operator == "|":
                result = _complement(multiply(_complement(a), _complement(b)))
            elif operator == "^":
                result = a ^ b
            else:
                raise ValueError(f"Unsupported Boolean operation {operator!r}")
        if len(result) > max_terms:
            raise ValueError("Symbolic phase gate count exceeded its guard")
        forms.append(result)
    return tuple(sorted(forms[rule.result]))


@dataclass(frozen=True)
class ProductOracle:
    """A gate list whose controlled-Z and controlled-X interpretations share controls."""

    width: int
    gates: tuple

    @classmethod
    def compile(cls, rule, width):
        if not 1 <= width <= 20 or any(i < 0 or i >= width for i in rule.sources):
            raise ValueError("Use an admitted search register of at most twenty qubits")
        return cls(width, product_gates(rule))

    def circuit(self, *, flag=False):
        """Emit a Qiskit circuit, recycling one clean wire for native gate lowering."""
        target = self.width
        scratch = self.width+int(flag)
        arities = [(positive | negative).bit_count()-int(not flag) for positive, negative in self.gates]
        use_scratch = any(arity >= 3 for arity in arities)
        circuit = QuantumCircuit(scratch+int(use_scratch))
        for positive, negative in self.gates:
            controls = [i for i in range(self.width) if (positive | negative) & (1 << i)]
            zeros = [i for i in controls if negative & (1 << i)]
            if zeros:
                circuit.x(zeros)
            if flag:
                self._toggle(circuit, controls, target, scratch)
            elif controls:
                phase_target = controls[-1]
                if len(controls) == 1:
                    circuit.z(phase_target)
                else:
                    circuit.h(phase_target)
                    self._toggle(circuit, controls[:-1], phase_target, scratch)
                    circuit.h(phase_target)
            else:
                circuit.global_phase += pi
            if zeros:
                circuit.x(zeros)
        return circuit

    @staticmethod
    def _toggle(circuit, controls, target, scratch):
        if not controls:
            circuit.x(target)
        elif len(controls) <= 2:
            circuit.mcx(controls, target)
        else:
            circuit.compose(synth_mcx_1_clean_kg24(len(controls)),
                            qubits=[*controls, target, scratch], inplace=True)

    def tensor_indices(self):
        """Return the controlled subspace of each native quantum gate, low bit first."""
        return tuple(tuple(1 if positive & (1 << i) else 0 if negative & (1 << i) else slice(None)
                           for i in range(self.width)) for positive, negative in self.gates)
