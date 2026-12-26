"""Desktop controls for the public BNET GPU API."""
from dataclasses import fields
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from PySide6 import QtCore, QtWidgets as W

from .bnet import load_bnet
from .bnet_cli import configuration
from .gui import Job
from .quantum.bnet_engine import (
    COMPILERS, INTERACTIVE_PROFILE, BnetSettings, MODES, plan_bnet, rejection_message, run_bnet,
)


MODE_LABELS = {
    "auto": "Automatic (direct GPU)",
    "direct": "Direct GPU",
    "tables": "GPU-generated tables",
    "grouped": "Grouped tables",
    "dense": "Coherent statevector",
    "tensor": "Coherent tensor contraction",
    "mps": "Coherent matrix product state",
}


def load_bnet_result(source):
    result = json.loads(Path(source).read_text(encoding="utf-8-sig"))
    if not isinstance(result, dict) or result.get("actual_mode") not in MODES:
        raise ValueError("Choose a completed BNET GPU result JSON file.")
    names = result.get("state_order")
    attractors = result.get("attractors")
    if (not isinstance(names, list) or not names or not all(isinstance(name, str) for name in names)
            or len(set(names)) != len(names) or not isinstance(attractors, list)):
        raise ValueError("BNET results need a state order and an attractor list.")
    fixed = result.get("fixed_inputs", {})
    if not isinstance(fixed, dict) or fixed.keys() - set(names):
        raise ValueError("The fixed inputs must refer to variables in the state order.")
    provenance = result.get("provenance")
    if provenance is not None and not isinstance(provenance, dict):
        raise ValueError("The BNET model provenance must be a JSON object.")
    for attractor in attractors:
        states = attractor.get("states") if isinstance(attractor, dict) else None
        if (not isinstance(states, list) or not states or attractor.get("period") != len(states)
                or any(not isinstance(state, list) or len(state) != len(names)
                       or any(bit not in (0, 1) for bit in state) for state in states)):
            raise ValueError("Every BNET attractor must contain one binary state per period step.")
    edges = result.get("regulatory_edges", [])
    if not isinstance(edges, list) or any(
            not isinstance(edge, list) or len(edge) != 2
            or any(type(node) is not int or not 0 <= node < len(names) for node in edge)
            for edge in edges):
        raise ValueError("Regulatory edges must connect variables in the state order.")
    counts = [cycle.get("sampled_starts") for cycle in attractors]
    unresolved = result.get("unresolved_trajectories")
    if any(type(n) is not int or n < 0 for n in counts + [unresolved] if n is not None):
        raise ValueError("Basin counts must be nonnegative integers.")
    samples = result.get("discovery_samples")
    if samples is not None:
        _check_discovery_samples(samples, len(names), counts, unresolved)
    return result


def _check_discovery_samples(samples, width, counts, unresolved):
    from collections import Counter

    if not isinstance(samples, list) or len(samples) > 256 or unresolved is None or None in counts:
        raise ValueError("Discovery states need the matching sampled basin counts.")
    assignments = Counter()
    for sample in samples:
        try:
            indexed = sample["attractor_index"]
            packed = bytes.fromhex(sample["state_hex"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError("Invalid packed discovery state.") from error
        if (len(packed) != (width+7)//8 or
                indexed is not None and (type(indexed) is not int or not 0 <= indexed < len(counts))):
            raise ValueError("Discovery states must match a known attractor or be unresolved.")
        assignments[indexed] += 1
    if assignments[None] != unresolved or [assignments[i] for i in range(len(counts))] != counts:
        raise ValueError("The discovery states do not match the recorded basin counts.")


def export_bnet_result(parent, result):
    filename, _ = W.QFileDialog.getSaveFileName(parent, "Export JSON", "bnet-result.json", "JSON (*.json)")
    if filename:
        try:
            Path(filename).write_text(json.dumps(result, indent=2, default=str)+"\n", encoding="utf-8")
        except OSError as error:
            W.QMessageBox.warning(parent, "Export failed", str(error))


def run_in_wsl(source, config, settings, planning, distribution):
    """Invoke the same public CLI from Windows using the existing WSL GPU environments."""
    command = ["wsl.exe", "-d", distribution, "--exec"]
    options = dict(encoding="utf-8", errors="replace", capture_output=True,
                   creationflags=subprocess.CREATE_NO_WINDOW)

    def discover(*arguments):
        result = subprocess.run([*command, *arguments], timeout=20, **options)
        if result.returncode:
            raise RuntimeError(result.stderr.strip() or "WSL path or environment lookup failed")
        return result.stdout.strip().lstrip("\ufeff")

    root = discover("wslpath", "-a", str(Path(__file__).resolve().parents[1]))
    model = discover("wslpath", "-a", str(Path(source).resolve()))
    home = discover("printenv", "HOME")
    environment = "atlantis-tensornet" if settings.mode in ("tensor", "mps") else "atlantis-gpu-phase2a"
    args = [*command, "timeout", "-k", "2s", f"{settings.timeout+3}s", "env",
            f"PYTHONPATH={root}", "PYTHONDONTWRITEBYTECODE=1", "OPENBLAS_NUM_THREADS=1",
            f"{home}/.venvs/{environment}/bin/python", "-m", "atlantis.bnet_cli", model]
    if config:
        args.extend(("--config", discover("wslpath", "-a", str(Path(config).resolve()))))
    for field in fields(settings):
        value = getattr(settings, field.name)
        flag = "--" + field.name.replace("_", "-")
        if type(value) is bool:
            if value:
                args.append(flag)
        else:
            args.extend((flag, str(value)))
    if planning:
        args.append("--plan")
    result = subprocess.run(args, timeout=settings.timeout+12, **options)
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"WSL discovery exited with status {result.returncode}")
    return json.loads(result.stdout.lstrip("\ufeff"))


class BnetDialog(W.QDialog):
    completed = QtCore.Signal(object)

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("BNET GPU Discovery")
        self.resize(660, 490)
        self.job = None
        self.result = None
        layout = W.QVBoxLayout(self)
        self.tabs = W.QTabWidget()
        setup = W.QWidget()
        form = W.QFormLayout(setup)
        advanced_page = W.QWidget()
        advanced = W.QFormLayout(advanced_page)
        self.tabs.addTab(setup, "Setup")
        self.tabs.addTab(advanced_page, "Advanced")
        self.output = W.QPlainTextEdit()
        self.output.setReadOnly(True)
        self.tabs.addTab(self.output, "Details")
        layout.addWidget(self.tabs)

        self.source = self._file(form, "BNET model", "BNET (*.bnet *.bnet.txt);;All files (*)")
        self.config = self._file(form, "Model configuration", "JSON (*.json)")
        self.config.setPlaceholderText("Optional JSON")
        self.input_overrides = None
        self.source.textChanged.connect(self._clear_inputs)
        self.config.textChanged.connect(self._clear_inputs)
        inspect = W.QPushButton("Configure external inputs…")
        inspect.clicked.connect(self._configure_inputs)
        form.addRow(inspect)
        self.wsl_distribution = None
        if os.name == "nt":
            self.wsl_distribution = W.QLineEdit("Ubuntu")
            self.wsl_distribution.setPlaceholderText("Leave blank to use the local Python process")
            advanced.addRow("WSL distribution", self.wsl_distribution)
        self.mode = W.QComboBox()
        for mode in MODES:
            self.mode.addItem(MODE_LABELS[mode], mode)
        form.addRow("Execution mode", self.mode)
        self.distribution = W.QComboBox()
        self.distribution.addItems(("uniform", "boolean", "threshold", "zero"))
        self.distribution.setToolTip("Boolean samples individual bits. Threshold samples declared levels.")
        advanced.addRow("Initial distribution", self.distribution)
        self.compiler = W.QComboBox()
        self.compiler.addItems(COMPILERS)
        self.compiler.setToolTip("Auto uses grouped ANF circuits and compiles rules that ANF rejects as exact "
                                 "ESOP or multi-stage circuits. ANF and adaptive reproduce earlier benchmarks.")
        advanced.addRow("Reversible compiler", self.compiler)
        self.confidence = W.QDoubleSpinBox()
        self.confidence.setDecimals(4)
        self.confidence.setRange(.5, .9999)
        self.confidence.setSingleStep(.01)
        self.confidence.setValue(.95)
        advanced.addRow("Audit confidence", self.confidence)
        self.fallback = W.QCheckBox("Permit reported CPU rules in a GPU hybrid run")
        advanced.addRow(self.fallback)
        self.options = {}
        controls = (("starts", "Starts / proposals", 1, 256), ("horizon", "Horizon", 1, 4096),
                    ("seed", "Seed", 0, 2**31-1), ("memory_mib", "GPU memory (MiB)", 1, 4096),
                    ("period", "Coherent search period", 1, 4), ("circuit_budget", "GPU circuit budget", 1, 50000), ("audit_samples", "Independent audit starts", 0, 10000))
        defaults = BnetSettings(**INTERACTIVE_PROFILE)
        for name, label, minimum, maximum in controls:
            control = W.QSpinBox()
            control.setRange(minimum, maximum)
            control.setValue(getattr(defaults, name))
            self.options[name] = control
            (form if name in ("starts", "horizon") else advanced).addRow(label, control)
        self.status = W.QLabel("Choose a BNET model to begin.")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        buttons = W.QHBoxLayout()
        layout.addLayout(buttons)
        self.plan = W.QPushButton("Check Plan")
        self.run = W.QPushButton("Run Discovery")
        self.export = W.QPushButton("Export JSON…")
        self.plan.clicked.connect(lambda: self._launch(True))
        self.run.clicked.connect(lambda: self._launch(False))
        self.export.clicked.connect(self._export)
        self.export.setEnabled(False)
        buttons.addWidget(self.export)
        buttons.addStretch()
        for button in (self.plan, self.run):
            buttons.addWidget(button)

    def _file(self, form, label, filters):
        row = W.QHBoxLayout()
        path = W.QLineEdit()
        browse = W.QPushButton("Browse…")

        def pick():
            selected, _ = W.QFileDialog.getOpenFileName(self, label, "", filters)
            if selected:
                path.setText(selected)

        browse.clicked.connect(pick)
        row.addWidget(path)
        row.addWidget(browse)
        form.addRow(label, row)
        return path

    def _launch(self, planning):
        if self.job is not None:
            return
        source, config = self.source.text().strip(), self.config.text().strip()
        if not source:
            self.status.setText("Choose a BNET model.")
            return
        settings = BnetSettings(mode=self.mode.currentData(), distribution=self.distribution.currentText(),
                                compiler=self.compiler.currentText(), confidence=self.confidence.value(),
                                allow_classical_rules=self.fallback.isChecked(),
                                direct_batch_size=INTERACTIVE_PROFILE["direct_batch_size"],
                                direct_pack_width=INTERACTIVE_PROFILE["direct_pack_width"],
                                timeout=INTERACTIVE_PROFILE["timeout"],
                                **{name: widget.value() for name, widget in self.options.items()})
        task = plan_bnet if planning else run_bnet
        wsl = self.wsl_distribution.text().strip() if self.wsl_distribution is not None else ""
        overrides = self.input_overrides

        def work(progress, cancel):
            payload = configuration(config or None)
            if overrides is not None:
                payload = dict(payload, inputs=overrides)
                if wsl:
                    with TemporaryDirectory() as directory:
                        path = Path(directory)/"bnet-inputs.json"
                        path.write_text(json.dumps(payload), encoding="utf-8")
                        return run_in_wsl(source, str(path), settings, planning, wsl)
            if wsl:
                return run_in_wsl(source, config, settings, planning, wsl)
            return task(load_bnet(source, **payload), settings)

        self.result = None
        self.status.setText("Checking the resource plan…" if planning else "Running GPU discovery…")
        self.output.clear()
        for tab in (0, 1):
            self.tabs.setTabEnabled(tab, False)
        for button in (self.plan, self.run, self.export):
            button.setEnabled(False)
        self.job = Job(work, self)
        self.job.success.connect(self._result)
        self.job.failure.connect(self._failure)
        self.job.finished.connect(self._finished)
        self.job.start()

    def _clear_inputs(self):
        self.input_overrides = None
        self.result = None
        self.export.setEnabled(False)
        self.status.setText("Ready to check the plan." if self.source.text().strip() else "Choose a BNET model to begin.")
        self.output.clear()

    def _configure_inputs(self):
        source = self.source.text().strip()
        try:
            payload = configuration(self.config.text().strip() or None)
            network = load_bnet(source, **payload)
        except (OSError, ValueError) as error:
            self._failure(str(error), "Could not read the model")
            return
        missing = network.metadata["external_inputs"]
        encoding = network.metadata["threshold_groups"]
        status = f"Declared threshold groups: {len(encoding)}."
        if not missing:
            self.status.setText(f"All variables have update rules. {status}")
            return
        dialog = W.QDialog(self)
        dialog.setWindowTitle("External inputs")
        dialog.resize(460, 520)
        layout = W.QVBoxLayout(dialog)
        scroll = W.QScrollArea()
        container = W.QWidget()
        form = W.QFormLayout(container)
        scroll.setWidget(container)
        scroll.setWidgetResizable(True)
        layout.addWidget(scroll)
        choices = {}
        values = network.clamped if self.input_overrides is None else self.input_overrides
        for name in missing:
            field = W.QComboBox()
            field.addItems(("Unset", "0", "1"))
            field.setCurrentIndex(values[name]+1 if name in values else 0)
            form.addRow(name, field)
            choices[name] = field
        buttons = W.QDialogButtonBox(W.QDialogButtonBox.StandardButton.Ok |
                                     W.QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if dialog.exec():
            self.input_overrides = {name: int(field.currentText()) for name,field in choices.items()
                                    if field.currentIndex()}
            unset = [name for name in missing if name not in self.input_overrides]
            inputs = ("Unset inputs: "+", ".join(unset) if unset else
                      f"Explicit values selected for {len(missing)} external inputs.")
            self.status.setText(f"{inputs}\n{status}")

    def _result(self, value):
        self.result = value
        self.output.setPlainText(json.dumps(value, indent=2, default=str))
        if "attractors" in value:
            count = len(value["attractors"])
            mode = MODE_LABELS[value["actual_mode"]]
            summary = f"{count} verified attractor{'s' if count != 1 else ''} · {mode}"
            if value["unresolved_trajectories"] is not None:
                summary += f" · {value['unresolved_trajectories']} unresolved"
            if value["cpu_rules"]:
                summary += f" · {len(value['cpu_rules'])} rules evaluated on CPU"
            self.status.setText(summary)
            self.completed.emit(value)
        elif value["rejection_reasons"]:
            rejected = len(value.get("rejected_rules", ()))
            self.status.setText((f"Plan rejected · {rejected} rules have no circuit" if rejected else "Plan rejected")
                                + ". Open Details for the reasons and suggested settings.")
            self.output.setPlainText(rejection_message(value)+"\n\n"+self.output.toPlainText())
        else:
            self.status.setText(f"Plan ready · {MODE_LABELS[value['selected_mode']]}")
        self.export.setEnabled(True)

    def _failure(self, details, heading):
        self.status.setText(f"{heading}. See Details.")
        self.output.setPlainText(details)
        self.tabs.setCurrentWidget(self.output)

    def _finished(self):
        self.job.deleteLater()
        self.job = None
        for tab in (0, 1):
            self.tabs.setTabEnabled(tab, True)
        if self.result is not None:
            self.tabs.setCurrentIndex(0)
        self.plan.setEnabled(True)
        self.run.setEnabled(True)

    def closeEvent(self, event):
        if self.job is not None:
            event.ignore()
            return
        super().closeEvent(event)

    def _export(self):
        if self.result is not None:
            export_bnet_result(self, self.result)
