"""Desktop views of verified BNET attractors and their sampled basins."""
from pathlib import Path

from PySide6 import QtCore, QtWidgets as W

from .bnet import load_bnet, regulatory_edges
from .plots import (bnet_attractor_figure, bnet_attractor_name, bnet_basin_figure,
                    bnet_network_figure)


class BnetResultsDialog(W.QDialog):
    def __init__(self, application, result, title, directory):
        super().__init__(application)
        self.application = application
        self.result = result
        self.title = title
        self.directory = directory
        self.attractors = result["attractors"]
        self.setWindowTitle(title)
        self.resize(720, 410)
        layout = W.QVBoxLayout(self)
        unresolved = result.get("unresolved_trajectories")
        counts = [cycle.get("sampled_starts") for cycle in self.attractors]
        sampled = unresolved is not None and all(count is not None for count in counts)
        total = sum(counts) + unresolved if sampled else 0
        count = len(self.attractors)
        summary = f"{count} verified attractor{'s' if count != 1 else ''}"
        if sampled:
            summary += f" · {total:,} discovery starts · {unresolved:,} unresolved"
            if result.get("sampling_law"):
                summary += f" · {result['sampling_law']} sampling"
        else:
            summary += " · Basin shares unavailable"
        status = W.QLabel(summary)
        status.setTextFormat(QtCore.Qt.TextFormat.PlainText)
        layout.addWidget(status)
        coverage = result.get("coverage")
        if coverage and "coverage_lower" in coverage:
            lower = coverage["coverage_lower"]
            confidence = 1-coverage["delta"]
            layout.addWidget(W.QLabel(f"Independent audit · combined coverage lower bound {lower:.2%} "
                                      f"at {confidence:.1%} confidence"))
        self.table = W.QTableWidget(count, 5)
        self.table.setHorizontalHeaderLabels(("Name", "Type", "Period", "Basin starts", "Sampled share"))
        self.table.setSelectionBehavior(W.QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(W.QAbstractItemView.SelectionMode.SingleSelection)
        self.table.horizontalHeader().setSectionResizeMode(W.QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(0, W.QHeaderView.ResizeMode.Stretch)
        self.table.setToolTip("Double-click a name to rename the attractor. JSON exports keep the name.")
        for index, cycle in enumerate(self.attractors):
            hits = counts[index]
            values = (bnet_attractor_name(cycle, index), "Fixed point" if cycle["period"] == 1 else "Cycle",
                      str(cycle["period"]), f"{hits:,} / {total:,}" if total else "—",
                      f"{hits/total:.1%}" if total else "—")
            for column, text in enumerate(values):
                item = W.QTableWidgetItem(text)
                if column:
                    item.setFlags(item.flags() & ~QtCore.Qt.ItemFlag.ItemIsEditable)
                self.table.setItem(index, column, item)
        self.table.itemChanged.connect(self.rename)
        layout.addWidget(self.table)

        actions = W.QHBoxLayout()
        self.state_grid = self.button(actions, "State Grid…", self.show_states)
        self.button(actions, "Basin Landscape…", self.show_basins).setEnabled(total > 0)
        if result.get("discovery_samples"):
            self.button(actions, "Project Starts…", lambda: self.show_basins(project_starts=True))
        self.button(actions, "Regulatory Network…", self.show_network)
        self.phase = W.QSpinBox()
        self.phase.setPrefix("Cycle state ")
        self.phase.setToolTip("State used to color the regulatory network")
        self.phase.setRange(1, 1)
        actions.addWidget(self.phase)
        layout.addLayout(actions)
        self.table.currentCellChanged.connect(self.update_selection)
        if count:
            self.table.selectRow(0)
        self.update_selection()

    def button(self, layout, label, callback):
        button = W.QPushButton(label)
        button.clicked.connect(lambda: self.application.safe(callback))
        layout.addWidget(button)
        return button

    def update_selection(self, *_):
        index = self.table.currentRow()
        period = self.attractors[index]["period"] if index >= 0 else 1
        self.phase.setRange(1, period)
        self.phase.setValue(1)
        self.phase.setEnabled(period > 1)
        self.state_grid.setEnabled(index >= 0)

    def rename(self, item):
        if item.column() == 0:
            index = item.row()
            name = item.text().strip() or f"Attractor {index+1}"
            self.attractors[index]["name"] = name
            if item.text() != name:
                item.setText(name)

    def show_states(self):
        index = self.table.currentRow()
        name = bnet_attractor_name(self.attractors[index], index)
        figure = bnet_attractor_figure(self.result, index)
        self.show_figure(figure, name, "Hover over a cell to see the variable and its state.")

    def show_basins(self, *, project_starts=False):
        title = "Discovery Start Projection" if project_starts else "Basin Landscape"
        self.application.start_job(lambda *_: bnet_basin_figure(self.result, project_starts=project_starts),
                                   lambda figure: self.show_figure(figure, title), self)

    def network_edges(self):
        if "regulatory_edges" in self.result:
            return self.result["regulatory_edges"]
        provenance = self.result.get("provenance") or {}
        name = provenance.get("basename")
        fingerprint = provenance.get("sha256")
        source = None
        if self.directory and name and fingerprint:
            candidate = self.directory / Path(name).name
            if candidate.is_file():
                network = load_bnet(candidate)
                if network.metadata["source"]["sha256"] == fingerprint:
                    source = network
        if source is None:
            path = self.application.file("Select the original BNET model",
                                         "BNET (*.bnet *.bnet.txt);;All files (*)")
            if not path:
                return None
            source = load_bnet(path)
        if (source.names != self.result["state_order"]
                or (fingerprint and source.metadata["source"]["sha256"] != fingerprint)):
            raise ValueError("Choose the BNET file used for this GPU run. Its fingerprint and state order must match.")
        edges = regulatory_edges(source)
        self.result["regulatory_edges"] = edges
        return edges

    def show_network(self):
        edges = self.network_edges()
        if edges is None:
            return
        index = self.table.currentRow()
        state = self.attractors[index]["states"][self.phase.value()-1] if index >= 0 else None
        label = ("Regulatory Network" if index < 0 else
                 f"Regulatory Network · {bnet_attractor_name(self.attractors[index], index)} · "
                 f"state {self.phase.value()}")
        self.application.start_job(
            lambda *_: bnet_network_figure(self.result, edges, state),
            lambda figure: self.show_figure(figure, label, "Hover over a node to see its name and state."), self)

    def show_figure(self, figure, label, help_text=None):
        window = self.application.show_figure(figure, f"{self.title} · {label}")
        if help_text:
            window.statusBar().showMessage(help_text)
