"""Desktop controls for the public BNET GPU API."""
from dataclasses import fields, replace
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from PySide6 import QtCore, QtWidgets as W

from .bnet import load_bnet
from .bnet_cli import configuration
from .bnet_archive import read_case, run_archive
from .gui import Job
from .quantum.bnet_engine import BnetSettings, COMPILERS, MODES, NATIVE_BATCH_LIMIT, plan_bnet, run_bnet


MODE_LABELS = {
    "auto": "Automatic (direct GPU)",
    "direct": "Direct GPU",
    "native": "Native cuStateVec",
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


def run_in_wsl(source, config, settings, planning, distribution, *, archive=None, prefix=0):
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
    model = discover("wslpath", "-a", str(Path(archive or source).resolve()))
    home = discover("printenv", "HOME")
    environment = "atlantis-tensornet" if settings.mode in ("native", "tensor", "mps") else "atlantis-gpu-phase2a"
    args = [*command, "timeout", "-k", "2s", f"{settings.timeout+3}s", "env",
            f"PYTHONPATH={root}", "PYTHONDONTWRITEBYTECODE=1", "OPENBLAS_NUM_THREADS=1",
            f"{home}/.venvs/{environment}/bin/python", "-m", "atlantis.bnet_cli"]
    args.extend(("--archive", model, "--archive-prefix", str(prefix)) if archive else [model])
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
    args.append("--compact")
    result = subprocess.run(args, timeout=settings.timeout+12, **options)
    if result.returncode:
        diagnostic = result.stderr.strip()
        _, separator, message = diagnostic.rpartition("atlantis.bnet_cli: error:")
        if separator:
            diagnostic = message.strip()
        raise RuntimeError(diagnostic or f"WSL discovery exited with status {result.returncode}")
    return json.loads(result.stdout.lstrip("\ufeff"))


class BnetDialog(W.QDialog):
    completed = QtCore.Signal(object)

    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle("BNET GPU Discovery")
        self.resize(660, 490)
        self.job = None
        self.result = None
        self.scale_cohort = False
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

        self.archive = self._file(form, "Archived benchmark cohort", "JSON (*.json)")
        self.archive.textChanged.connect(self._archive_changed)
        self.archive_status = W.QLabel("Choose a benchmark cohort or load your own BNET.")
        self.archive_status.setWordWrap(True)
        form.addRow(self.archive_status)
        self.catalog_path = Path(__file__).resolve().parents[1]/"case-studies"/"CATALOG.json"
        if self.catalog_path.is_file():
            choose_case = W.QPushButton("Choose a benchmark model…")
            choose_case.clicked.connect(self._choose_case)
            form.addRow(choose_case)
        self.prefix = W.QSpinBox()
        self.prefix.setRange(0, 65536)
        self.prefix.setSpecialValueText("Full cohort")
        form.addRow("Archived starts", self.prefix)
        self.optimize_cohort = W.QCheckBox("Split groups when it reduces distinct quantum input preparations")
        advanced.addRow(self.optimize_cohort)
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
                    ("period", "Coherent search period", 1, 4), ("audit_samples", "Independent audit starts", 0, 10000),
                    ("timeout", "Run limit (seconds)", 1, 295), ("circuit_budget", "Aer circuits / native batches", 1, 50000),
                    ("direct_batch_size", "GPU batch", 1, 128),
                    ("direct_pack_width", "Packed width (0 or 2–12)", 0, 12))
        defaults = BnetSettings()
        for name, label, minimum, maximum in controls:
            control = W.QSpinBox()
            control.setRange(minimum, maximum)
            control.setValue({"circuit_budget": 50000, "direct_batch_size": 128, "timeout": 290,
                              "direct_pack_width": 12}.get(name, getattr(defaults, name)))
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
        self.landscape = W.QPushButton("Basin landscape…")
        self.landscape.setEnabled(False)
        self.landscape.clicked.connect(self._landscape)
        buttons.addWidget(self.export)
        buttons.addWidget(self.landscape)
        buttons.addStretch()
        for button in (self.plan, self.run):
            buttons.addWidget(button)
        self.mode.currentIndexChanged.connect(self._mode_changed)

    def _mode_changed(self):
        native = self.mode.currentData()=="native"
        self.options["circuit_budget"].setMaximum(NATIVE_BATCH_LIMIT if native else 50000)
        if native and self.scale_cohort and self.options["circuit_budget"].value()==50000:
            self.options["circuit_budget"].setValue(250000)
        if native and self.compiler.currentText()=="adaptive":
            self.compiler.setCurrentText("auto")
        self.compiler.model().item(self.compiler.findText("adaptive")).setEnabled(not native)
        for widget in (self.fallback, self.optimize_cohort, self.options["direct_batch_size"]):
            widget.setEnabled(not native)
        self.options["direct_pack_width"].setEnabled(self.mode.currentData() in ("auto", "direct"))

    def _choose_case(self):
        cases = json.loads(self.catalog_path.read_text(encoding="utf-8"))
        labels = [f"{case['condition']} · {case['starts']:,} starts" if case.get("source_benchmark") else
                  f"Case {case['case']} · {case['condition']} · cohort {case['replicate']}" for case in cases]
        label, choose = W.QInputDialog.getItem(
            self, "Benchmark models", "Condition and cohort", labels, 0, False)
        if choose:
            selected = cases[labels.index(label)]
            self.archive.setText(str(self.catalog_path.parent/selected["manifest"]))

    def _archive_changed(self, text):
        self.scale_cohort = False
        self._clear_inputs()
        if not text.strip():
            self.archive_status.setText("Choose a cohort manifest from case-studies, or load your own BNET.")
            return
        try:
            case = read_case(text)
        except (ValueError, OSError) as error:
            self.archive_status.setText(str(error))
            return
        self.scale_cohort = case["schema"]=="atlantis-source-cohort-v1" and case["case"] in range(5,12)
        self.archive_status.setText(f"{case['condition']} · cohort {case['replicate']} · "
                                    f"{case['starts']:,} archived starts · {case['horizon']} updates")
        self.options["direct_pack_width"].setValue(12)
        self.options["direct_batch_size"].setValue(128)
        self.options["circuit_budget"].setValue(250000 if self.scale_cohort and self.mode.currentData()=="native"
                                                else 50000)
        self.fallback.setChecked(False)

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
        archive, prefix = self.archive.text().strip(), self.prefix.value()
        if not source and not archive:
            self.status.setText("Choose a BNET model or an archived cohort.")
            return
        settings = BnetSettings(mode=self.mode.currentData(), distribution=self.distribution.currentText(),
                                compiler=self.compiler.currentText(), confidence=self.confidence.value(),
                                allow_classical_rules=self.fallback.isChecked(),
                                **{name: widget.value() for name, widget in self.options.items()})
        if settings.mode=="native":
            settings = replace(settings, allow_classical_rules=False, direct_pack_width=0)
        elif settings.mode not in ("auto", "direct"):
            settings = replace(settings, direct_pack_width=0)
        if archive:
            native = settings.mode=="native"
            settings = replace(settings, mode="native" if native else "direct", audit_samples=0,
                               allow_classical_rules=False,
                               direct_split_diverse_groups=not native and self.optimize_cohort.isChecked(),
                               direct_packed_keys=not native and self.optimize_cohort.isChecked())
        task = plan_bnet if planning else run_bnet
        wsl = self.wsl_distribution.text().strip() if self.wsl_distribution is not None else ""
        overrides = self.input_overrides

        def work(progress, cancel):
            if archive:
                if wsl:
                    return run_in_wsl(None, None, settings, planning, wsl, archive=archive, prefix=prefix)
                return run_archive(archive, settings, planning=planning, prefix=prefix)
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
        for button in (self.plan, self.run, self.export, self.landscape):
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
        self.landscape.setEnabled(False)
        loaded = self.source.text().strip() or self.archive.text().strip()
        self.status.setText("Ready to check the plan." if loaded else "Choose a BNET model to begin.")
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
        display = {key: data for key, data in value.items() if key not in ("transient_lengths", "discovery_samples")}
        if "attractors" in value:
            rows = value["attractors"]
            display["attractor_count"] = len(rows)
            display["attractors"] = [{key: data for key,data in row.items() if key!="states"} for row in rows[:25]]
            if len(rows)>25:
                display["attractor_preview_note"] = "Showing 25 attractors. Export JSON for all cycles and their states."
        self.output.setPlainText(json.dumps(display, indent=2, default=str))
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
            self.status.setText("Plan rejected. Open Details for the reasons.")
        else:
            self.status.setText(f"Plan ready · {MODE_LABELS[value['selected_mode']]}")
        self.export.setEnabled(True)
        self.landscape.setEnabled(bool(value.get("attractors")) and
                                  all(row.get("sampled_starts") is not None for row in value["attractors"]))

    def _landscape(self):
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg, NavigationToolbar2QT
        from .bnet_landscape import basin_figure
        from .basin_trajectories import attractor_id

        figure = basin_figure(self.result, limit=60)
        canvas = FigureCanvasQTAgg(figure)
        dialog = W.QDialog(self)
        dialog.resize(940, 720)
        dialog.setWindowTitle("ATLANTIS – Basin landscape")
        content = W.QVBoxLayout(dialog)
        content.addWidget(NavigationToolbar2QT(canvas, dialog))
        content.addWidget(canvas)
        rows = self.result["attractors"]
        archived = "original_cohort_starts" in self.result
        table = W.QTableWidget(len(rows), 5 if archived else 4)
        headers = ("Attractor", "Biological fate", "Period", "Starts in basin")
        table.setHorizontalHeaderLabels((*headers, "Full-cohort reference") if archived else headers)
        table.setEditTriggers(W.QAbstractItemView.EditTrigger.NoEditTriggers)
        for i, row in enumerate(rows):
            values = (row.get("attractor_id") or attractor_id(row["states"]), row.get("fate", "Unclassified"),
                      row["period"], row["sampled_starts"])
            if archived:
                values += (row.get("reference_full_cohort_basin_count") or "—",)
            for j, value in enumerate(values):
                table.setItem(i, j, W.QTableWidgetItem(str(value)))
        table.horizontalHeader().setStretchLastSection(True)
        table.resizeColumnsToContents()
        table.setMaximumHeight(160)
        content.addWidget(table)
        dialog.exec()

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
