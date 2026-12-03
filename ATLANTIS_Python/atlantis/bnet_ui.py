"""Desktop controls for the public BNET GPU API."""
from dataclasses import fields
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from PySide6 import QtWidgets as W

from .bnet import load_bnet
from .bnet_cli import configuration
from .gui import Job
from .quantum.bnet_engine import BnetSettings, MODES, plan_bnet, run_bnet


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
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("BNET GPU Attractor Discovery")
        self.resize(800, 580)
        self.job = None
        layout = W.QVBoxLayout(self)
        form = W.QFormLayout()
        layout.addLayout(form)
        self.source = self._file(form, "BNET model", "BNET (*.bnet *.bnet.txt);;All files (*)")
        self.config = self._file(form, "Input / encoding JSON", "JSON (*.json)")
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
            form.addRow("WSL distribution", self.wsl_distribution)
        self.mode = W.QComboBox()
        self.mode.addItems(MODES)
        form.addRow("Execution mode", self.mode)
        self.distribution = W.QComboBox()
        self.distribution.addItems(("uniform", "boolean", "threshold", "zero"))
        self.distribution.setToolTip("Boolean samples individual bits. Threshold samples declared levels.")
        form.addRow("Initial distribution", self.distribution)
        self.compiler = W.QComboBox()
        self.compiler.addItems(("anf", "adaptive"))
        form.addRow("Reversible compiler", self.compiler)
        self.confidence = W.QDoubleSpinBox()
        self.confidence.setDecimals(4)
        self.confidence.setRange(.5, .9999)
        self.confidence.setSingleStep(.01)
        self.confidence.setValue(.95)
        form.addRow("Audit confidence", self.confidence)
        self.fallback = W.QCheckBox("Permit reported CPU rules in a GPU hybrid run")
        form.addRow(self.fallback)
        self.options = {}
        controls = (("starts", "Starts / proposals", 1, 256), ("horizon", "Horizon", 1, 4096),
                    ("seed", "Seed", 0, 2**31-1), ("memory_mib", "GPU memory (MiB)", 1, 4096),
                    ("period", "Coherent search period", 1, 4), ("audit_samples", "Independent audit starts", 0, 10000))
        defaults = BnetSettings()
        for name, label, minimum, maximum in controls:
            control = W.QSpinBox()
            control.setRange(minimum, maximum)
            control.setValue(getattr(defaults, name))
            self.options[name] = control
            form.addRow(label, control)
        buttons = W.QHBoxLayout()
        layout.addLayout(buttons)
        self.plan = W.QPushButton("Review resource plan")
        self.run = W.QPushButton("Run GPU discovery")
        self.export = W.QPushButton("Export JSON")
        self.plan.clicked.connect(lambda: self._launch(True))
        self.run.clicked.connect(lambda: self._launch(False))
        self.export.clicked.connect(self._export)
        self.export.setEnabled(False)
        for button in (self.plan, self.run, self.export):
            buttons.addWidget(button)
        self.output = W.QPlainTextEdit()
        self.output.setReadOnly(True)
        layout.addWidget(self.output)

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
            self.output.setPlainText("Choose a BNET model.")
            return
        settings = BnetSettings(mode=self.mode.currentText(), distribution=self.distribution.currentText(),
                                compiler=self.compiler.currentText(), confidence=self.confidence.value(),
                                allow_classical_rules=self.fallback.isChecked(),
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

        self.output.setPlainText("Planning…" if planning else "Running GPU discovery…")
        for button in (self.plan, self.run, self.export):
            button.setEnabled(False)
        self.job = Job(work, self)
        self.job.success.connect(self._result)
        self.job.failure.connect(lambda details, _: self.output.setPlainText(details))
        self.job.finished.connect(self._finished)
        self.job.start()

    def _clear_inputs(self):
        self.input_overrides = None

    def _configure_inputs(self):
        source = self.source.text().strip()
        try:
            payload = configuration(self.config.text().strip() or None)
            network = load_bnet(source, **payload)
        except (OSError, ValueError) as error:
            self.output.setPlainText(str(error))
            return
        missing = network.metadata["external_inputs"]
        encoding = network.metadata["threshold_groups"]
        status = f"Declared threshold groups: {len(encoding)}."
        if not missing:
            self.output.setPlainText(f"All variables have update rules. {status}")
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
            self.output.setPlainText(f"{inputs}\n{status}")

    def _result(self, value):
        self.output.setPlainText(json.dumps(value, indent=2, default=str))
        self.export.setEnabled(True)

    def _finished(self):
        self.job.deleteLater()
        self.job = None
        self.plan.setEnabled(True)
        self.run.setEnabled(True)

    def closeEvent(self, event):
        if self.job is not None:
            event.ignore()
            return
        super().closeEvent(event)

    def _export(self):
        filename, _ = W.QFileDialog.getSaveFileName(self, "Export JSON", "bnet-result.json", "JSON (*.json)")
        if filename:
            try:
                Path(filename).write_text(self.output.toPlainText()+"\n", encoding="utf-8")
            except OSError as error:
                W.QMessageBox.warning(self, "Export failed", str(error))
