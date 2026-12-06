"""Import the published iMC1010v1 regulatory table as a conditioned Boolean map."""
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256
import re


WORKBOOK_SHA256 = "5fda62b33b0a323fd094940558158a61ffec382f08497ee5b247f28870a661ff"
THRESHOLD = r"(?P<entity>[\w-]+(?:\(e\))?)\s*(?P<sign>[<>])\s*(?P<value>-?\d+(?:\.\d+)?(?:[Ee][+-]?\d+)?)\s*(?P<unit>M\b)?"
TOKEN = re.compile(rf'\s*(?:{THRESHOLD}|(?P<word>"[^"\n]+"|[A-Za-z][A-Za-z0-9_]*)|(?P<paren>[()]))')
# Stable locus aliases used in the historical rule column. GatR uses the
# two-locus AND in the published synchronous reduction.
ALIASES = {"alls": ("b0504",), "cita": ("b0619",), "citb": ("b0620",),
           "cra": ("b0080",), "gatr": ("b2087", "b2090"), "gutr": ("b2707",)}
STIMULI = frozenset({"dipyridyl", "heat shock", "high nad", "high osmolarity", "lbmedia",
                    "oxidative stress", "rich medium", "salicylate", "stress", "stringent"})


def atom_name(value):
    return " ".join(value.strip('"').casefold().split())


def tokens(expression):
    # The source has a single trailing C-style comment on the allR rule.
    text = re.sub(r"\s*/\*[^*]*\*/\s*$", "", expression).strip()
    offset = 0
    while offset < len(text):
        match = TOKEN.match(text, offset)
        if match is None:
            raise ValueError(f"Unrecognized expression near {text[offset:offset+24]!r}")
        if match["entity"]:
            value = Decimal(match["value"])
            yield f"{match['entity'].casefold()}{match['sign']}{value:f}" + ("m" if match["unit"] else "")
        else:
            word = match["word"] or match["paren"]
            yield word if word in {"NOT", "AND", "OR", "(", ")"} else atom_name(word)
        offset = match.end()


def parse(expression):
    """Parse parentheses, prefix NOT, then AND and OR in decreasing precedence."""
    items = iter(tokens(expression))
    lookahead = next(items, None)

    def take():
        nonlocal lookahead
        token, lookahead = lookahead, next(items, None)
        return token

    def primary():
        token = take()
        if token == "NOT":
            return "!", primary()
        if token == "(":
            child = group(0)
            if take() != ")":
                raise ValueError("Missing closing parenthesis")
            return child
        if token in {None, "AND", "OR", ")"}:
            raise ValueError(f"Expected a source atom, got {token!r}")
        return token

    operators = {"OR": (0, "|"), "AND": (1, "&")}

    def group(minimum):
        child = primary()
        while lookahead in operators and operators[lookahead][0] >= minimum:
            precedence, operator = operators[take()]
            child = operator, child, group(precedence+1)
        return child

    result = group(0)
    if lookahead is not None:
        raise ValueError(f"Unexpected trailing token {lookahead!r}")
    return result


def atoms(tree):
    if isinstance(tree, str):
        return {tree}
    return set().union(*(atoms(child) for child in tree[1:]))


@dataclass(frozen=True)
class SourceTable:
    genes: dict
    expressions: dict
    macros: dict


def read_workbook(path):
    import xlrd

    data = path.read_bytes()
    if sha256(data).hexdigest() != WORKBOOK_SHA256:
        raise ValueError("Use the fingerprinted author-distributed iMC1010v1 workbook")
    book = xlrd.open_workbook(file_contents=data, on_demand=True)
    try:
        sheet = book.sheet_by_name("Regulation List")
        if sheet.row_values(0)[:3] != ["bNum", "Gene", "Rule"]:
            raise ValueError("Unexpected iMC1010v1 column layout")
        genes, expressions, macros = {}, {}, {}
        for row in range(1, sheet.nrows):
            tag, symbol, expression = (str(value).strip() for value in sheet.row_values(row)[:3])
            if not re.fullmatch(r"b[0-9]{4}", tag) or tag in genes:
                raise ValueError(f"Invalid or duplicate source gene on workbook row {row+1}")
            genes[tag] = symbol
            if expression:
                expressions[tag] = expression
            label, formula = (str(sheet.cell_value(row, col)).strip() for col in (5, 8))
            if label and formula.startswith("("):
                macros[atom_name(label)] = formula
        if (len(genes), len(expressions), len(macros)) != (1010, 583, 17):
            raise ValueError(f"Unexpected source census {len(genes)}, {len(expressions)}, {len(macros)}")
        return SourceTable(genes, expressions, macros)
    finally:
        book.release_resources()


def symbol_groups(table):
    symbols = defaultdict(list)
    for tag in table.expressions:
        symbols[atom_name(table.genes[tag])].append(tag)
    return {name: tuple(tags) for name, tags in symbols.items()}


def source_parses(table):
    trees, errors = {}, {}
    for name, expression in (table.expressions | table.macros).items():
        try:
            trees[name] = parse(expression)
        except ValueError as error:
            errors[name] = str(error)
    return trees, errors


@dataclass(frozen=True)
class RegulatoryModel:
    table: SourceTable
    trees: dict
    regulators: dict
    input_symbols: dict

    @classmethod
    def compile(cls, table):
        trees, errors = source_parses(table)
        if errors:
            raise ValueError(f"Unsupported source rules: {errors}")
        referenced = set().union(*(atoms(tree) for tree in trees.values()))
        groups = symbol_groups(table) | ALIASES
        regulators = {name: groups[name] for name in sorted(referenced & groups.keys())}
        invalid = [name for name, tags in regulators.items() if (len(tags) != 1 and name != "gatr")
                   or not set(tags) <= table.expressions.keys()]
        if invalid:
            raise ValueError(f"Ambiguous or unavailable source gene bindings: {invalid}")
        boundary = referenced-regulators.keys()-table.macros.keys()-{"on", "off"}
        unknown = boundary-STIMULI-{name for name in boundary if re.fullmatch(THRESHOLD, name, flags=re.I)}
        if unknown:
            raise ValueError(f"Unrecognized biological inputs: {sorted(unknown)}")
        return cls(table, trees, regulators,
                   {name: f"imc_input_{i:03d}" for i, name in enumerate(sorted(boundary))})

    def sources(self, name):
        """Collect stable gene loci and independent boundary atoms after macro expansion."""
        genes, boundary = set(), set()
        for atom in atoms(self.trees[name]):
            if atom in self.table.macros:
                nested_genes, nested_boundary = self.sources(atom)
                genes.update(nested_genes)
                boundary.update(nested_boundary)
            elif atom in self.regulators:
                genes.update(self.regulators[atom])
            elif atom in self.input_symbols:
                boundary.add(atom)
        return genes, boundary

    def export(self, path, conditions):
        """Write all gene rules and require an explicit condition for each boundary atom."""
        def render(tree, call_stack=()):
            if isinstance(tree, str):
                if tree in self.table.macros:
                    if tree in call_stack:
                        raise ValueError("Circular transcription factor condition alias")
                    return render(self.trees[tree], (*call_stack, tree))
                if tree in self.regulators:
                    tags = self.regulators[tree]
                    return tags[0] if len(tags) == 1 else f"({' & '.join(tags)})"
                if tree in {"on", "off"}:
                    return str(int(tree == "on"))
                return self.input_symbols[tree]
            op, *children = tree
            if op == "!":
                return f"!({render(children[0], call_stack)})"
            return f"({render(children[0], call_stack)} {op} {render(children[1], call_stack)})"

        lines = ["targets,factors"]
        boundary = {}
        for tag in self.table.expressions:
            lines.append(f"{tag},{render(self.trees[tag])}")
        for atom in sorted(set().union(*(self.sources(tag)[1] for tag in self.table.expressions))):
            if atom not in conditions or conditions[atom] not in (0, 1):
                raise ValueError(f"Provide an explicit Boolean value for {atom!r}")
            boundary[self.input_symbols[atom]] = int(conditions[atom])
        path.write_text("\n".join(lines)+"\n", encoding="utf-8", newline="\n")
        return boundary
