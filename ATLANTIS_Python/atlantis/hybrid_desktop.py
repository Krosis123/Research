"""Desktop entry point for the same native hybrid DA used by the CLI and API."""
from pathlib import Path
import json

from .analysis import CancelledError
from .quantum.bnet_engine import BnetSettings, run_bnet


def execute(network, rows, settings, fates, allocation, progress, cancel):
    def tick(completed, horizon, active):
        if cancel():
            raise CancelledError("Hybrid DA cancelled")
        progress(completed / horizon, f"Tick {completed}/{horizon}, {active} trajectories updated")

    if cancel():
        raise CancelledError("Hybrid DA cancelled")
    result = run_bnet(network, settings, initial_states=rows, verify_transitions=True, progress=tick)
    if fates is not None:
        result["cell_fate_summary"] = fates.annotate(result["attractors"], allocation)
    return result


def open_analysis(window):
    from PySide6 import QtWidgets as W

    if not window.networks or window.networks[0].weights is not None:
        raise ValueError("Open a BNET or TISON Boolean regulatory network first")
    dialog = W.QDialog(window)
    dialog.setWindowTitle("Native GPU Deterministic Analysis")
    form = W.QFormLayout(dialog)
    fields = {}
    for key, label, lower, upper, default in (
        ("starts", "Starting states", 1, 256, 8),
        ("horizon", "Trajectory horizon", 1, 4096, 256),
        ("seed", "Search seed", 0, 2147483647, 42),
        ("memory_mib", "GPU budget (MiB)", 3, 4096, 128),
        ("timeout", "Timeout (seconds)", 1, 295, 120),
        ("circuit_budget", "GPU batch budget", 1, 500000, 12000),
    ):
        item = W.QSpinBox(dialog)
        item.setRange(lower, upper)
        item.setValue(default)
        form.addRow(label, item)
        fields[key] = item
    if window.states is not None:
        if not 1 <= len(window.states) <= 256:
            raise ValueError("Hybrid DA accepts 1–256 explicit starting states")
        fields["starts"].setValue(len(window.states))
        fields["starts"].setEnabled(False)
    allocation = W.QComboBox(dialog)
    allocation.addItems(("mutual", "non_mutual"))
    if window.tison_fates is not None:
        form.addRow("Cell fate allocation", allocation)
    buttons = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel, dialog)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    form.addRow(buttons)
    if not dialog.exec():
        return
    path, _ = W.QFileDialog.getSaveFileName(window, "Save Hybrid DA results", "hybrid-da.json", "JSON (*.json)")
    if not path:
        return
    settings = BnetSettings(mode="native", compiler="auto", **{key: item.value() for key, item in fields.items()})
    network = window.networks[0].copy()
    rows = window.states.copy() if window.states is not None else None
    fates, method = window.tison_fates, allocation.currentText()

    def complete(result):
        Path(path).write_text(json.dumps(result, indent=2), encoding="utf-8")
        message = (f"{len(result['attractors'])} attractors and "
                   f"{result['unresolved_trajectories']} unresolved starts. Saved to {path}")
        W.QMessageBox.information(window, "Native GPU Deterministic Analysis", message)

    window.start_job(lambda progress, cancel: execute(network, rows, settings, fates, method, progress, cancel), complete)
