"""Quantum configuration and comparison within the existing ATLANTIS desktop."""
import json
from pathlib import Path
from PySide6 import QtWidgets as W
from .quantum.engine import Settings,preflight
from .experiments import execute,JobStore


class QuantumDialog(W.QDialog):
    def __init__(self,app):
        super().__init__(app); self.app=app; self.result=None
        from .quantum.ibm import IBMAccount
        self.account=IBMAccount();self.backend_name=''
        self.finished.connect(lambda _:self.account.disconnect())
        self.setWindowTitle('Quantum Analysis')
        self.resize(640, 480)
        layout=W.QVBoxLayout(self)
        self.tabs = W.QTabWidget()
        setup = W.QWidget()
        form = W.QFormLayout(setup)
        advanced_page = W.QWidget()
        advanced = W.QFormLayout(advanced_page)
        self.tabs.addTab(setup, 'Setup')
        self.tabs.addTab(advanced_page, 'Advanced')
        self.output = W.QPlainTextEdit()
        self.output.setReadOnly(True)
        self.tabs.addTab(self.output, 'Details')
        layout.addWidget(self.tabs)

        self.network=W.QComboBox(); self.network.addItems([n.name for n in app.networks]); form.addRow('Network variant',self.network)
        self.engine = W.QComboBox()
        for engine, label in (
            ('reduced', 'Classical reference'),
            ('aer', 'Aer statevector (CPU)'),
            ('aer_gpu', 'Aer statevector (GPU)'),
            ('aer_mps', 'Aer matrix product state (CPU)'),
            ('cuquantum_tn', 'cuTensorNet contraction (GPU)'),
            ('cuquantum_mps', 'cuTensorNet matrix product state (GPU)'),
            ('ibm', 'IBM Quantum hardware'),
        ):
            self.engine.addItem(label, engine)
        form.addRow('Backend', self.engine)
        self.precision=W.QComboBox(); self.precision.addItems(['double','single']); advanced.addRow('Simulation precision',self.precision)
        self.bond_cap=W.QSpinBox(); self.bond_cap.setRange(0,1048576); self.bond_cap.setSpecialValueText('Uncapped')
        advanced.addRow('MPS maximum bond',self.bond_cap)
        self.counting = W.QComboBox()
        self.counting.addItem('Exact classical count', 'exact')
        self.counting.addItem('Ideal phase-estimation reference', 'qpe_ideal')
        self.counting.addItem('Phase-estimation circuit', 'qpe_aer')
        advanced.addRow('Counting', self.counting)
        self.stop = W.QComboBox()
        self.stop.addItem('Classical coverage audit', 'classical_audit')
        self.stop.addItem('Phase-estimation heuristic', 'qpe')
        self.stop.addItem('Stop at configured limits', 'bounded')
        advanced.addRow('Stopping policy', self.stop)
        self.fields={}
        field_labels = ['Evolution steps (T)', 'Search shots', 'Counting precision (bits)', 'Counting shots',
                        'Random seed', 'Maximum rounds', 'Maximum qubits', 'Memory limit (MiB)', 'Timeout (seconds)']
        for label_text, (name,value,lo,hi) in zip(field_labels, [('T',3,1,10000),('shots',256,1,100000),('counting_precision',3,1,10),
            ('counting_shots',128,1,100000),('seed',42,0,2147483647),('max_rounds',12,1,1000),
            ('max_qubits',22,1,1000),('max_memory_mib',1024,1,1048576),('timeout_seconds',120,1,3600)]):
            box=W.QSpinBox();box.setRange(lo,hi);box.setValue(value);self.fields[name]=box
            (form if name in ('T', 'shots') else advanced).addRow(label_text,box)
        self.noise=W.QDoubleSpinBox();self.noise.setRange(0,.2);self.noise.setDecimals(4);self.noise.setSingleStep(.001)
        advanced.addRow('Depolarizing gate noise probability',self.noise)
        account = W.QPushButton('IBM Account…')
        account.clicked.connect(lambda: self.safe(self.ibm))
        advanced.addRow(account)
        root = Path(__file__).resolve().parents[2]
        runner = root / 'ATLANTIS_Python/tools/erbb004_update.py'
        if runner.is_file() and (root / 'research_sources/erbb004.bnet').is_file():
            benchmark = W.QPushButton('Open ErbB IBM Benchmark…')
            benchmark.clicked.connect(lambda: self.safe(self.open_benchmark))
            advanced.addRow(benchmark)
        self.engine.currentIndexChanged.connect(self.update_backend_controls)
        self.update_backend_controls()

        self.scientific_status=W.QLabel('Ready.')
        self.scientific_status.setWordWrap(True)
        layout.addWidget(self.scientific_status)
        row = W.QHBoxLayout()
        layout.addLayout(row)
        history = W.QPushButton('Job History…')
        history.clicked.connect(lambda: self.safe(self.history))
        row.addWidget(history)
        self.result_menu = W.QPushButton('Results')
        menu = W.QMenu(self.result_menu)
        for title, callback in (
            ('Compare with Classical…', self.compare),
            ('Export JSON…', self.export),
            ('Plot Measurements…', self.plot),
            ('Measurement Landscape…', self.measurement_landscape),
            ('Classical Basin Landscape…', self.classical_basin_landscape),
        ):
            menu.addAction(title).triggered.connect(lambda checked=False, method=callback: self.safe(method))
        self.result_menu.setMenu(menu)
        self.result_menu.setEnabled(False)
        row.addWidget(self.result_menu)
        row.addStretch()
        for title, callback in (('Check Plan', self.check), ('Run Analysis', self.launch)):
            button = W.QPushButton(title)
            button.clicked.connect(lambda checked=False, method=callback: self.safe(method))
            row.addWidget(button)

    def update_backend_controls(self):
        mode = self.engine.currentData()
        self.precision.setEnabled(mode in ('aer', 'aer_gpu', 'cuquantum_tn', 'cuquantum_mps'))
        self.bond_cap.setEnabled(mode in ('aer_mps', 'cuquantum_mps'))

    def open_benchmark(self):
        import subprocess
        import sys

        root = Path(__file__).resolve().parents[2]
        runner = root / 'ATLANTIS_Python/tools/erbb004_update.py'
        python = Path(sys.executable).with_name('python.exe') if sys.platform == 'win32' else sys.executable
        subprocess.Popen([str(python), '-i', str(runner)], cwd=root,
                         creationflags=getattr(subprocess, 'CREATE_NEW_CONSOLE', 0))

    def safe(self, callback):
        try:
            callback()
        except Exception as error:
            self.show_error(str(error), callback.__name__.capitalize() + ' failed', 'ATL-Q-' + callback.__name__.upper())

    def show_error(self, message, heading='Analysis failed', code='ATL-Q-RUN'):
        self.scientific_status.setText(f"[{code}] {heading.rstrip('.')}. See Details.")
        self.output.appendPlainText(f"\n[{code}] {heading.rstrip('.')}\n{message}")
        self.tabs.setCurrentWidget(self.output)

    def settings(self):
        return Settings(engine=self.engine.currentData(),counting_mode=self.counting.currentData(),precision=self.precision.currentText(),
            mps_max_bond_dimension=self.bond_cap.value() or None,
            stop_policy=self.stop.currentData(),noise_probability=self.noise.value(),**{k:v.value() for k,v in self.fields.items()})

    def selected(self):
        if self.network.currentIndex() < 0:
            raise ValueError('Load a network in Generate Network first.')
        return self.app.networks[self.network.currentIndex()].copy()

    def check(self):
        assessment=preflight(self.selected(),self.settings())
        self.scientific_status.setText(
            'Preflight passed. Execution has not started.' if assessment['eligible']
            else '[ATL-Q-PREFLIGHT] Preflight rejected these settings. No circuit was executed. ' + ' '.join(assessment['reasons']))
        self.output.setPlainText(json.dumps(assessment,indent=2));return assessment

    def launch(self):
        if not self.check()['eligible']:return
        net=self.selected();settings=self.settings()
        if settings.engine=='ibm':
            from .quantum.hardware import run_hardware
            from .quantum.adapter import QuantumNetwork
            from .quantum.ross.circuits import search_circuit
            if not self.backend_name:raise ValueError('Connect your IBM account and select a QPU first')
            if settings.counting_mode!='qpe_aer':raise ValueError('Select Phase-estimation circuit under Advanced for IBM Quantum hardware')
            circuit,_=search_circuit(QuantumNetwork(net),settings.T,[],0)
            prepared=self.account.prepare(circuit,self.backend_name,settings.shots)
            summary=json.dumps(prepared[2],indent=2)
            answer=W.QMessageBox.question(self,'Confirm potentially paid QPU analysis',
                summary+'\nSubmit up to 24 search/count circuits, each capped at 60 seconds QPU execution?\nLater counting/suppression circuits may cost more. Provider pricing applies. No automatic retries.',
                W.QMessageBox.Yes|W.QMessageBox.No,W.QMessageBox.No)
            if answer!=W.QMessageBox.Yes:return
            self.app.start_job(lambda progress,cancel:run_hardware(net,settings,self.account,self.backend_name,
                confirmed=True,progress=progress,cancel=cancel),self.complete,self,on_error=self.show_error)
            return
        self.app.start_job(lambda progress,cancel:execute(net,settings,progress,cancel),
                           self.complete,self,on_error=self.show_error)

    def complete(self,result):
        self.result=result
        self.result_menu.setEnabled(True)
        status=result.get('status','')
        completeness={
            'complete_classically_certified':'Classical coverage audit certified completeness at the configured horizon.',
            'complete_qpe_heuristic':'Ideal-model QPE evidence supports completeness. No completeness certificate.',
            'inconclusive_coverage_evidence':'Inconclusive discovery. The full-count estimate lacks sufficient coverage evidence.',
        }.get(status,'Inconclusive discovery. Additional attractors may exist.')
        self.scientific_status.setText(
            f"{result.get('taxonomy','Quantum analysis')}. "
            f"{len(result.get('cycles',[]))} reported attractors passed individual classical verification. "
            + completeness)
        self.output.setPlainText(json.dumps(result,indent=2))

    def compare(self):
        if not self.result:raise ValueError('Run or reopen a quantum result first')
        from .io import network_from_dict
        from .states import all_states
        from .analysis import deterministic_analysis
        net=network_from_dict(self.result['network'])
        if net.n>16: raise ValueError('Exact comparison limited to 65536 states')
        result=deterministic_analysis(net,all_states(net.n),10000)
        rows=[{'cycle':[''.join(map(str,row)) for row in a.states],'basin':a.basin} for a in result.attractors]
        self.output.setPlainText(json.dumps({'network_hash':self.result['network_hash'],
            'classical':rows,'classical_unresolved':result.unresolved,'quantum':self.result['cycles'],
            'quantum_status':self.result['status'],'quantum_basin_sizes':None},indent=2))
        self.tabs.setCurrentWidget(self.output)

    def export(self):
        if not self.result: raise ValueError('No quantum result to export')
        path,_=W.QFileDialog.getSaveFileName(self,'Export experiment','quantum-result.json','JSON (*.json)')
        if path:Path(path).write_text(json.dumps(self.result,indent=2),encoding='utf8')

    def plot(self):
        if not self.result:raise ValueError('No result')
        from matplotlib.figure import Figure
        records=[h for h in self.result['history'] if h['kind']=='measurements']
        if not records:raise ValueError('No measurements')
        fig=Figure(figsize=(10,5));ax=fig.subplots()
        # Initial distribution only; suppressed rounds are different distributions.
        counts=records[0]['counts'];total=sum(counts.values())
        ax.bar(list(counts),[v/total for v in counts.values()]);ax.tick_params(axis='x',rotation=60)
        ax.set_xlabel('Measured state');ax.set_ylabel('Observed frequency');ax.set_title(self.result['taxonomy']+' — first search round')
        fig.tight_layout();self.app.show_figure(fig,'Quantum measurements')

    def show_measurement_landscape(self, counts, title):
        from .plots import result_peak_landscape

        total = sum(counts.values())
        if total <= 0:
            raise ValueError('No measurements are available for this landscape.')
        ordered = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        figure = result_peak_landscape(
            [state for state, _ in ordered], [count/total for _, count in ordered],
            f'{title}\n{total:,} shots', 'Share of measured shots')
        self.app.show_figure(figure, 'Measurement Landscape')

    def measurement_landscape(self):
        if not self.result:
            raise ValueError('Run or reopen a quantum result first.')
        history = self.result.get('history', [])
        source = self.result.get('taxonomy', 'Quantum analysis')
        search = next((row['counts'] for row in history if row['kind'] == 'measurements' and row.get('counts')), None)
        if search:
            self.show_measurement_landscape(search, f'{source} · first search round')
            return
        phases = next((row['phase_counts'] for row in history
                       if row['kind'] == 'qpe_measurements' and row.get('phase_counts')), None)
        if phases:
            self.show_measurement_landscape(phases, f'{source} · first phase-estimation round')
            return
        raise ValueError('This result contains no recorded measurement counts.')

    def classical_basin_landscape(self):
        from .plots import result_peak_landscape
        from .quantum.basin_reference import basin_reference

        if not self.result:
            raise ValueError('Run or reopen a quantum result first.')
        result = self.result

        def show(reference):
            result['classical_basin_reference'] = reference
            attractors = reference['attractors']
            names = [f"Attractor {i}"+(" · run match" if row['reported_in_quantum_run'] else '')
                     for i, row in enumerate(attractors, 1)]
            scope = 'all conditioned Boolean starts' if reference['exhaustive'] else 'sampled Boolean starts'
            figure = result_peak_landscape(
                names, [row['share'] for row in attractors],
                f"Classical basin reference · {reference['starts']:,} {scope}\n"
                f"{reference['unresolved']:,} unresolved at horizon {reference['horizon']}",
                'Share of classical starts')
            if self.result is result:
                self.output.setPlainText(json.dumps(result, indent=2))
            self.app.show_figure(figure, 'Classical Basin Landscape')

        if 'classical_basin_reference' in result:
            show(result['classical_basin_reference'])
            return
        self.app.start_job(lambda progress, cancel: basin_reference(result, progress, cancel),
                           show, self, on_error=self.show_error)

    def history(self):
        store=JobStore();rows=store.list()
        d=W.QDialog(self);d.setWindowTitle('Persistent quantum jobs');box=W.QVBoxLayout(d)
        listing=W.QListWidget();box.addWidget(W.QLabel('Saved jobs (creation time | status | ID)'));box.addWidget(listing)
        for row in rows:listing.addItem(row['created']+' | '+row['status']+' | '+row['id'])
        def open_selected():
            i=listing.currentRow()
            if i>=0 and rows[i]['result']:self.complete(json.loads(rows[i]['result']));d.accept()
        b=W.QPushButton('Open selected result');b.clicked.connect(lambda:self.safe(open_selected));box.addWidget(b)
        b=W.QPushButton('Mark interrupted jobs after restart')
        def recover():
            if self.app.job and self.app.job.isRunning():raise ValueError('An active job is still running')
            store.recover();d.accept()
        b.clicked.connect(lambda:self.safe(recover));box.addWidget(b);d.resize(800,400);d.exec()

    def ibm(self):
        from .quantum.ibm import IBMAccount
        d=W.QDialog(self);d.setWindowTitle('IBM Quantum — ephemeral account');layout=W.QFormLayout(d)
        account=self.account;token=W.QLineEdit();token.setEchoMode(W.QLineEdit.Password)
        instance=W.QLineEdit();backends=W.QComboBox();status=W.QPlainTextEdit();status.setReadOnly(True)
        def show_account_status(callback):
            try:
                callback()
            except Exception as error:
                status.appendPlainText(f'\n[ATL-Q-IBM] The IBM account or job request failed.\n{error}')
        layout.addRow('API key (memory only)',token);layout.addRow('Instance CRN',instance);layout.addRow('QPU',backends)
        def connect():
            secret=token.text();token.clear()
            account.connect(secret,instance.text());secret=None
            backends.clear();backends.addItems([b['name'] for b in account.backends()])
            self.backend_name=backends.currentText()
            status.setPlainText('Connected. Credentials are not saved. Live hardware validation is pending.')
        b=W.QPushButton('Connect / discover QPUs');b.clicked.connect(lambda:show_account_status(connect));layout.addRow(b)
        b=W.QPushButton('Disconnect');b.clicked.connect(lambda:(account.disconnect(),token.clear(),backends.clear(),status.setPlainText('Disconnected')));layout.addRow(b)
        backends.currentTextChanged.connect(lambda name:setattr(self,'backend_name',name))
        layout.addRow('Account and job status',status)
        job_id=W.QLineEdit();job_id.setPlaceholderText('Paste an existing IBM job ID')
        layout.addRow('Existing provider job ID',job_id)
        def provider_status():status.setPlainText(account.status(job_id.text()))
        b=W.QPushButton('Retrieve provider status');b.clicked.connect(lambda:show_account_status(provider_status));layout.addRow(b)
        retrieved = {}
        def provider_result():
            retrieved.clear()
            view_measurements.setEnabled(False)
            counts = account.result(job_id.text())
            status.setPlainText(json.dumps(counts,indent=2))
            retrieved.update(counts)
            view_measurements.setEnabled(bool(retrieved))
        b=W.QPushButton('Retrieve completed measurements');b.clicked.connect(lambda:show_account_status(provider_result));layout.addRow(b)
        view_measurements = W.QPushButton('Measurement Landscape…')
        view_measurements.setEnabled(False)
        view_measurements.clicked.connect(lambda: show_account_status(
            lambda: self.show_measurement_landscape(retrieved, 'Retrieved IBM job measurements')))
        layout.addRow(view_measurements)
        job_id.textChanged.connect(lambda: view_measurements.setEnabled(False))
        b=W.QPushButton('Cancel provider job');b.clicked.connect(lambda:show_account_status(lambda:account.cancel(job_id.text())));layout.addRow(b)
        layout.addRow(W.QLabel('Close this dialog to configure IBM execution and actual QPE counting.\nCredentials remain only in memory until Disconnect or the analysis dialog closes.'))
        d.resize(650,500);d.exec()
