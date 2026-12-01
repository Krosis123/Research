"""Desktop controls for the public BNET GPU API."""
import json
from pathlib import Path

from PySide6 import QtWidgets as W

from .bnet import load_bnet
from .bnet_cli import configuration
from .gui import Job
from .quantum.bnet_engine import BnetSettings, MODES, plan_bnet, run_bnet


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
        self.mode = W.QComboBox()
        self.mode.addItems(MODES)
        form.addRow("Execution mode", self.mode)
        self.distribution = W.QComboBox()
        self.distribution.addItems(("uniform", "zero"))
        form.addRow("Initial distribution", self.distribution)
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
                                allow_classical_rules=self.fallback.isChecked(),
                                **{name: widget.value() for name, widget in self.options.items()})
        task = plan_bnet if planning else run_bnet

        def work(progress, cancel):
            return task(load_bnet(source, **configuration(config or None)), settings)

        self.output.setPlainText("Planning…" if planning else "Running GPU discovery…")
        for button in (self.plan, self.run, self.export):
            button.setEnabled(False)
        self.job = Job(work, self)
        self.job.success.connect(self._result)
        self.job.failure.connect(lambda details, _: self.output.setPlainText(details))
        self.job.finished.connect(self._finished)
        self.job.start()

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
