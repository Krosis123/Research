import os,time
os.environ['QT_QPA_PLATFORM']='offscreen'
import numpy as np
import pytest
from pathlib import Path
from PySide6 import QtGui, QtWidgets as W
from atlantis.gui import Application
from atlantis.guide import GuideWindow
from atlantis.figure_window import FigureWindow
from atlantis.analysis import deterministic_analysis,probabilistic_analysis
from atlantis.plots import landscape_figure
from conftest import ROOT,EXAMPLES


@pytest.mark.parametrize('name',[p.stem for p in (ROOT/'atlantis/assets/guide').glob('*.json')])
def test_all_guide_windows_render(qtapp,name,tmp_path):
    d=GuideWindow(name);d.show();qtapp.processEvents()
    assert d.width()>100 and d.height()>50
    assert d.grab().save(str(tmp_path/(name+'.png')))
    assert d.controls
    d.close()


def test_gui_network_import_workflow(qtapp,monkeypatch):
    w=Application();w.generate_network();d=w.dialogs[-1]
    d.controls['Ok'].click();d=w.dialogs[-1]
    monkeypatch.setattr(w,'file',lambda *a,**k:str(EXAMPLES/'Case Study 1/Input Files/NetworkFile.csv'))
    d.controls['BrowseNetworkFile'].click();d.controls['Ok'].click()
    assert w.networks[0].n==11 and w.controls['DeterministicAnalysis'].isEnabled()
    w.close()


def test_desktop_home_loads_example_and_opens_gpu_discovery(qtapp):
    window = Application()
    assert not window.controls['DeterministicAnalysis'].isEnabled()
    example = next(button for button in window.findChildren(W.QPushButton)
                   if button.text() == 'Load Yeast Example')
    example.click()
    assert window.networks[0].n == 11
    assert '11 nodes' in window.network_status.text()
    assert window.controls['DeterministicAnalysis'].isEnabled()
    window.controls['BnetDiscovery'].click()
    dialog = window.dialogs[-1]
    assert dialog.tabs.tabText(dialog.tabs.currentIndex()) == 'Setup'
    assert dialog.mode.currentData() == 'auto'
    dialog.close()
    window.close()


def test_desktop_preserves_bounded_basin_search(qtapp, monkeypatch, tmp_path):
    import json

    from atlantis.io import load_network

    model = tmp_path / 'fixed.bnet'
    model.write_text('targets, factors\nA, A\n', encoding='utf-8')
    output = tmp_path / 'bounded-basins.json'
    window = Application()
    search = window.controls['BoundedSearch']
    assert not search.isEnabled()
    window.set_network(load_network(model))
    assert search.isEnabled()
    monkeypatch.setattr(W.QInputDialog, 'getInt', lambda *args: (2, True))
    monkeypatch.setattr(W.QFileDialog, 'getSaveFileName', lambda *args: (str(output), ''))
    monkeypatch.setattr(W.QMessageBox, 'information', lambda *args: None)
    monkeypatch.setattr(window, 'start_job', lambda work, complete: complete(work(lambda *_: None, lambda: False)))
    search.trigger()
    report = json.loads(output.read_text(encoding='utf-8'))
    assert report['exhaustive'] and report['starts'] == 2 and report['unresolved'] == 0
    assert [row['starts'] for row in report['basins']] == [1, 1]
    window.close()


def test_bnet_setup_run_and_export(qtapp, monkeypatch, tmp_path):
    import json
    import atlantis.bnet_ui as bnet_ui

    network = tmp_path / 'test.bnet'
    network.write_text('targets, factors\nx, x\n', encoding='utf-8')
    payload = dict(attractors=[{'period': 1, 'states': [[1]]}], actual_mode='direct',
                   unresolved_trajectories=0, cpu_rules={}, state_order=['x'],
                   provenance={'basename': network.name})
    seen = []

    def run(model, settings):
        seen.append((model.names, settings.mode, settings.allow_classical_rules))
        return payload

    monkeypatch.setattr(bnet_ui, 'run_bnet', run)
    monkeypatch.setattr(bnet_ui, 'plan_bnet', lambda *args: dict(selected_mode='direct', rejection_reasons=[]))
    window = Application()
    window.load_example()
    window.bnet_quantum()
    dialog = window.dialogs[-1]
    dialog.source.setText(str(network))
    if dialog.wsl_distribution is not None:
        dialog.wsl_distribution.clear()
    dialog.plan.click()
    assert dialog.job.wait(5000)
    qtapp.processEvents()
    assert dialog.export.isEnabled()
    assert not window.controls['VisualizeResults'].isEnabled()
    assert not window.controls['ExportResults'].isEnabled()
    dialog.run.click()
    assert dialog.job.wait(5000)
    qtapp.processEvents()
    assert seen == [(['x'], 'auto', False)]
    assert dialog.status.text() == '1 verified attractor · Direct GPU · 0 unresolved'
    assert dialog.export.isEnabled()
    assert window.networks[0].name == 'Yeast cell cycle'
    assert network.name in window.results_status.text()
    exported = tmp_path / 'result.json'
    monkeypatch.setattr(W.QFileDialog, 'getSaveFileName', lambda *args: (str(exported), ''))
    dialog.export.click()
    assert json.loads(exported.read_text(encoding='utf-8')) == payload
    dialog.close()
    window.controls['VisualizeResults'].click()
    results = window.dialogs[-1]
    results.state_grid.click()
    figure = window.windows[-1].figure
    assert figure.atlantis_data['states'].tolist() == [[1]]
    assert figure.axes[0].format_coord(0, 0) == 'x · On'
    exported_home = tmp_path / 'main-window-result.json'
    monkeypatch.setattr(W.QFileDialog, 'getSaveFileName', lambda *args: (str(exported_home), ''))
    window.controls['ExportResults'].click()
    assert json.loads(exported_home.read_text(encoding='utf-8')) == payload
    window.close()


def test_desktop_opens_saved_bnet_cycle(qtapp, monkeypatch, tmp_path):
    import json

    saved = tmp_path / 'saved-cycle.json'
    result = dict(actual_mode='direct', state_order=['x', 'external'],
                  fixed_inputs={'external': 1}, provenance={'basename': 'cycle.bnet'},
                  attractors=[{'period': 2, 'states': [[0, 1], [1, 1]]}])
    saved.write_text(json.dumps(result), encoding='utf-8')
    window = Application()
    monkeypatch.setattr(window, 'file', lambda *args: str(saved))
    window.open_bnet_results()
    assert window.bnet_result == result
    assert not window.networks
    window.controls['VisualizeResults'].click()
    dialog = window.dialogs[-1]
    assert dialog.table.item(0, 1).text() == 'Cycle'
    assert dialog.table.item(0, 3).text() == '—'
    dialog.state_grid.click()
    figure = window.windows[-1].figure
    assert figure.atlantis_data['node_names'].tolist() == ['x']
    assert figure.atlantis_data['states'].tolist() == [[0], [1]]
    assert figure.axes[0].format_coord(0, 1) == 'Cycle step 1 · x · On'
    window.close()


def test_bnet_results_show_named_basins_and_graph(qtapp, monkeypatch):
    from atlantis.plots import bnet_basin_figure, bnet_network_figure

    run = dict(state_order=['A', 'B', 'Input'], fixed_inputs={'Input': 1},
               regulatory_edges=[[0, 0], [2, 1]], unresolved_trajectories=1,
               attractors=[
                   {'name': 'Resting', 'period': 1, 'states': [[0, 1, 1]], 'sampled_starts': 2},
                   {'period': 1, 'states': [[1, 1, 1]], 'sampled_starts': 1},
               ], discovery_samples=[
                   {'state_hex': '20', 'attractor_index': 0},
                   {'state_hex': '60', 'attractor_index': 0},
                   {'state_hex': 'e0', 'attractor_index': 1},
                   {'state_hex': 'a0', 'attractor_index': None},
               ])
    window = Application()
    window.set_bnet_result(run)
    window.visualize()
    dialog = window.dialogs[-1]
    assert dialog.table.item(0, 0).text() == 'Resting'
    assert dialog.table.item(0, 3).text() == '2 / 4'
    assert dialog.table.item(1, 4).text() == '25.0%'
    dialog.table.item(1, 0).setText('Active')
    assert run['attractors'][1]['name'] == 'Active'
    dialog.table.selectRow(1)
    monkeypatch.setattr(window, 'start_job', lambda work, complete, _: complete(work(None, None)))
    dialog.show_network()
    figure = window.windows[-1].figure
    assert figure.atlantis_data['regulatory_edges'].tolist() == [[0, 0], [2, 1]]
    x, y = figure.atlantis_data['positions'][2]
    assert figure.axes[0].format_coord(x, y) == 'Input · On · Fixed input'
    assert 'Active' in window.windows[-1].windowTitle()
    dialog.show_basins()
    figure = window.windows[-1].figure
    assert figure.atlantis_data['attractor_names'].tolist() == ['Resting', 'Active']
    assert figure.atlantis_data['sampled_shares'].tolist() == [0.5, 0.25]
    assert figure.atlantis_data['unresolved_share'].item() == 0.25
    assert figure.atlantis_data['peak_heights'].tolist() == [0.5, 0.25]
    assert figure.atlantis_data['grid'].max() == 0.5
    dialog.show_basins(project_starts=True)
    assert 'Discovery Start Projection' in window.windows[-1].windowTitle()
    summary = bnet_basin_figure({key: value for key, value in run.items() if key != 'discovery_samples'})
    assert 'Saved basin counts' in summary.axes[0].get_title()
    assert bnet_network_figure(run, []).atlantis_data['positions'].shape == (3, 2)
    window.close()


def test_quantum_warning_explains_missing_network(qtapp, monkeypatch):
    shown = []

    def inspect_warning(dialog):
        dialog.ensurePolished()
        label = dialog.findChild(W.QLabel, 'qt_msgbox_label')
        label.ensurePolished()
        assert label.palette().color(QtGui.QPalette.ColorRole.WindowText).name() == '#202020'
        shown.append(label.text())
        return W.QMessageBox.StandardButton.Ok

    monkeypatch.setattr(W.QMessageBox, 'exec', inspect_warning)
    window = Application()
    window.quantum_button.click()
    assert len(shown) == 1
    assert 'No network is loaded.' in shown[0]
    assert 'Use Generate Network' in shown[0]
    window.close()


def test_gui_analysis_worker_and_result_table(qtapp,yeast,yeast_states,monkeypatch):
    w=Application();w.set_network(yeast);w.states=yeast_states;w.analysis_menu(False);d=w.dialogs[-1]
    failures=[];monkeypatch.setattr('atlantis.gui.show_warning',lambda *a:failures.append(a[-1]))
    w.run_analysis(d,False)
    deadline=time.monotonic()+20
    while w.job.isRunning() and time.monotonic()<deadline:qtapp.processEvents();time.sleep(.01)
    qtapp.processEvents()
    assert not w.job.isRunning() and not failures
    assert len(w.results[yeast.name]['deterministic'].attractors)==7
    assert w.controls['VisualizeResults'].isEnabled()
    w.close()


def test_gui_plot_worker(qtapp,yeast,yeast_states,monkeypatch):
    w=Application();w.set_network(yeast);w.states=yeast_states
    w.results={yeast.name:{'deterministic':deterministic_analysis(yeast,yeast_states,200)}}
    w.visualize();d=w.dialogs[-1];failures=[]
    monkeypatch.setattr('atlantis.guide.show_warning',lambda *a:failures.append(a[-1]))
    w.plot_from_dialog(d)
    deadline=time.monotonic()+30
    while w.job.isRunning() and time.monotonic()<deadline:qtapp.processEvents();time.sleep(.01)
    qtapp.processEvents()
    assert not w.job.isRunning() and not failures
    assert any(isinstance(x,FigureWindow) for x in w.windows)
    w.close()


def test_landscape_controls_use_upstream_energy_levels(qtapp, yeast, yeast_states, monkeypatch):
    from atlantis.plots import landscape_values

    probability = probabilistic_analysis(yeast, yeast_states, max_steps=40, prune=True)
    window = Application()
    window.set_network(yeast)
    window.results = {yeast.name: {'probabilistic': probability}}
    window.visualize()
    dialog = window.dialogs[-1]
    assert not dialog.controls['Plot'].isEnabled()
    assert not dialog.controls['SelectedNoiseReductionFactor'].isEnabled()
    dialog.controls['CheckPELandscape'].click()
    assert dialog.controls['Plot'].isEnabled()
    assert dialog.controls['SelectedNoiseReductionFactor'].isEnabled()
    assert dialog.controls['SelectedColorSchemeAttractorLandscape'].isEnabled()
    assert dialog.text('SelectedNoiseReductionFactor') == '8'
    dialog.controls['ExportAttractorLandscape'].click()
    assert dialog.controls['EditFormatAttractorLandscape'].isEnabled()
    dialog.controls['ExportAttractorLandscape'].click()
    monkeypatch.setattr(window, 'start_job', lambda work, complete, _: complete(work(None, None)))
    window.plot_from_dialog(dialog)
    figure = window.windows[-1].figure
    values, _, _ = landscape_values(probability.states, 'energy', probabilistic=probability, factor=17)
    np.testing.assert_allclose(figure.atlantis_data['values'], values)
    dialog.controls['CheckPELandscape'].click()
    assert not dialog.controls['SelectedNoiseReductionFactor'].isEnabled()
    assert not dialog.controls['Plot'].isEnabled()
    window.close()


def test_analysis_enables_random_sample_size_and_trajectory_picker(qtapp, yeast, yeast_states, tmp_path, monkeypatch):
    from PySide6.QtTest import QTest
    from atlantis.io import save_states

    window = Application()
    window.set_network(yeast)
    window.analysis_menu(True)
    dialog = window.dialogs[-1]
    picker = dialog.controls['BrowseTrajectoryBounds']
    assert not picker.isEnabled()
    dialog.controls['MapTrajectory'].click()
    assert picker.isEnabled()
    bounds = tmp_path / 'trajectory.mat'
    save_states(bounds, yeast_states[:2])
    monkeypatch.setattr(window, 'file', lambda *args: str(bounds))
    picker.click()
    np.testing.assert_array_equal(dialog.bounds, yeast_states[:2])
    dialog.controls['MapTrajectory'].click()
    assert not picker.isEnabled()
    dialog.controls['GenerateStates'].click()
    states_dialog = window.dialogs[-1]
    sample_size = states_dialog.controls['EditSampleSize']
    assert sample_size.isEnabled() and states_dialog.checked('AllCombinations')
    QTest.keyClicks(sample_size, '16')
    assert states_dialog.checked('RandomSample')
    assert sample_size.text() == '16'
    states_dialog.controls['Ok'].click()
    assert window.states.shape == (16, yeast.n)
    window.close()


def test_ibm_landscapes_keep_observed_shots_and_classical_basins_separate(qtapp, monkeypatch):
    from atlantis.expressions import from_expressions
    from atlantis.io import network_to_dict

    model = from_expressions({'A': 'A', 'B': '!B'})
    model.clamped = {'B': 1}
    window = Application()
    window.set_network(model)
    window.quantum_analysis()
    dialog = window.dialogs[-1]
    result = dict(taxonomy='physical QPU result', cycles=[['11']],
                  network=network_to_dict(model), parameters={'engine': 'ibm', 'seed': 3},
                  basin_sizes=None, history=[
                      {'kind': 'measurements', 'counts': {'11': 7, '01': 1}},
                      {'kind': 'measurements', 'counts': {'01': 140}},
                  ])
    dialog.complete(result)
    actions = {action.text(): action for action in dialog.result_menu.menu().actions()}
    actions['Measurement Landscape…'].trigger()
    measured = window.windows[-1].figure
    assert measured.atlantis_data['peak_labels'].tolist() == ['11', '01']
    assert measured.atlantis_data['peak_heights'].tolist() == [.875, .125]
    assert measured.axes[0].get_zlabel() == 'Share of measured shots'
    monkeypatch.setattr(window, 'start_job', lambda work, complete, *_args, **_opts: complete(work(None, None)))
    actions['Classical Basin Landscape…'].trigger()
    classical = window.windows[-1].figure
    assert classical.atlantis_data['peak_heights'].tolist() == [.5, .5]
    reference = result['classical_basin_reference']
    assert reference['exhaustive'] and reference['starts'] == 2 and reference['unresolved'] == 0
    assert [row['reported_in_quantum_run'] for row in reference['attractors']] == [False, True]
    assert result['basin_sizes'] is None
    assert classical.axes[0].get_zlabel() == 'Share of classical starts'
    window.close()


@pytest.mark.parametrize('probabilistic', [False, True])
def test_analysis_buttons_are_readable_in_dark_mode(qtapp, yeast, probabilistic):
    original = qtapp.palette()
    dark = QtGui.QPalette(original)
    role = QtGui.QPalette.ColorRole
    for entry in (role.Window, role.Base, role.Button):
        dark.setColor(entry, QtGui.QColor('#242424'))
    for entry in (role.WindowText, role.Text, role.ButtonText):
        dark.setColor(entry, QtGui.QColor('#f2f2f2'))
    qtapp.setPalette(dark)
    window = Application()
    try:
        window.set_network(yeast)
        window.analysis_menu(probabilistic)
        dialog = window.dialogs[-1]
        for name, text in (('GenerateStates', 'Generate States'), ('CustomStates', 'Load States…'), ('Ok', 'Run')):
            button = dialog.controls[name]
            button.ensurePolished()
            assert button.isVisible() and button.isEnabled()
            assert button.text() == text
            assert button.palette().color(role.ButtonText).name() == '#202020'
            assert button.palette().color(role.Button).name() == '#f6f6f6'
        if probabilistic:
            trajectory = dialog.controls['MapTrajectory']
            trajectory.ensurePolished()
            assert trajectory.palette().color(role.WindowText).name() == '#202020'
            assert trajectory.palette().color(role.Base).name() == '#ffffff'
        dialog.controls['GenerateStates'].click()
        states_dialog = window.dialogs[-1]
        sample = states_dialog.controls['RandomSample']
        sample.ensurePolished()
        assert sample.palette().color(role.WindowText).name() == '#202020'
        assert sample.palette().color(role.Base).name() == '#ffffff'
        assert not sample.isChecked() and states_dialog.checked('AllCombinations')
        option = W.QStyleOptionButton()
        sample.initStyleOption(option)
        rect = sample.style().subElementRect(W.QStyle.SubElement.SE_RadioButtonIndicator, option, sample)
        center = rect.center() * sample.devicePixelRatioF()
        assert sample.grab().toImage().pixelColor(center).name() == '#ffffff'
        sample.click()
        assert sample.grab().toImage().pixelColor(center).name() == '#245f94'
        states_dialog.controls['AllCombinations'].click()
        states_dialog.controls['Ok'].click()
        assert window.states.shape == (2048, yeast.n)
        assert qtapp.palette().color(role.ButtonText).name() == '#f2f2f2'
    finally:
        window.close()
        qtapp.setPalette(original)


def test_figure_controls(qtapp,yeast,yeast_states):
    d=deterministic_analysis(yeast,yeast_states,200);f=landscape_figure(yeast_states,'basin',d,seed=83)
    w=FigureWindow(f);w.show();qtapp.processEvents()
    w.toggle_annotations();assert all(not a.get_visible() for a in f.atlantis_data['annotations'])
    w.toggle_surface();assert not f.atlantis_data['surface'].get_visible()
    w.toggle_contour();w.invert();assert f.axes[0].zaxis_inverted()
    w.alpha(.3);assert f.atlantis_data['surface'].get_alpha()==.3
    w.recolor('winter');w.close()


def test_rotating_yeast_basin_preserves_matlab_peaks(qtapp, yeast, yeast_states):
    from atlantis.plots import basin_preview_faces
    from matplotlib.backend_bases import MouseButton
    from scipy.io import loadmat
    from types import SimpleNamespace

    original = loadmat(ROOT / 'validation/matlab_yeast_deterministic.mat', simplify_cells=True)
    expected = {tuple(np.asarray(row[0]).ravel()): float(row[2]) for row in original['attractorTable']}
    result = deterministic_analysis(yeast, yeast_states, 200)
    figure = landscape_figure(yeast_states, 'basin', result, seed=42)
    data = figure.atlantis_data
    np.testing.assert_array_equal(data['values'], [expected.get(tuple(state), 0.) for state in yeast_states])
    assert sorted(np.rint(data['values'][data['values']>0]*2048).astype(int)) == [1, 7, 7, 9, 109, 151, 1764]
    window = FigureWindow(figure)
    surface = data['surface']
    preview = window.preview_surface
    assert surface.get_visible() and not preview.get_visible()
    saved_grid = data['grid'].copy()
    window.begin_rotation(SimpleNamespace(inaxes=figure.axes[0], button=MouseButton.LEFT))
    window.canvas.draw()
    assert preview.get_visible() and not surface.get_visible()
    faces = basin_preview_faces(*data['preview_grid'])
    assert len(preview.get_paths()) == len(faces) < 100
    assert len(surface.get_paths()) == 180**2
    assert faces[:, :, 2].max() == 1764/2048
    assert set(data['values'][data['values'] > 0]).issubset(faces[:, :, 2].ravel())
    assert not window.points.get_visible()
    np.testing.assert_array_equal(data['grid'], saved_grid)
    window.restore_surface()
    assert surface.get_visible() and not preview.get_visible()
    assert window.points.get_visible()
    window.close()


def test_result_reopening(qtapp,yeast,yeast_states,tmp_path,monkeypatch):
    from atlantis.io import export_results
    d=deterministic_analysis(yeast,yeast_states,200)
    probability = probabilistic_analysis(yeast, yeast_states, max_steps=15, prune=True)
    probability.fates = ['Example fate'] + ['']*(len(probability.states)-1)
    probability.trajectory = np.array([0, 3, 1])
    export_results(tmp_path / 'Yeast', yeast, d, probability)
    window = Application()
    monkeypatch.setattr(W.QFileDialog, 'getExistingDirectory', lambda *args: str(tmp_path))
    window.open_results()
    assert len(window.results[yeast.name]['deterministic'].attractors) == 7
    assert not window.results[yeast.name]['deterministic'].fate_propensities
    reopened = window.results[yeast.name]['probabilistic']
    assert reopened.fates == probability.fates
    np.testing.assert_array_equal(reopened.trajectory, probability.trajectory)
    window.close()


def test_large_network_sketch_before_analysis(qtapp, monkeypatch):
    from atlantis.expressions import from_expressions

    network = from_expressions({f'N{i}': f'N{i+1}' if i < 103 else '0' for i in range(105)})
    window = Application()
    window.set_network(network)
    window.sketch_network()
    dialog = window.dialogs[-1]
    dialog.controls['BioGraph'].setChecked(True)
    monkeypatch.setattr(window, 'start_job', lambda work, complete: complete(work(None, None)))
    dialog.controls['Ok'].click()
    figure = window.windows[-1].figure
    assert figure.atlantis_data['regulatory_edges'].shape == (103, 2)
    assert len(figure.atlantis_data['positions']) == 105
    assert figure.axes[0].format_coord(*figure.atlantis_data['positions']['N104']) == 'N104'
    window.close()


def test_native_graphviz_svg_viewer(qtapp,yeast,tmp_path):
    from atlantis.graphviz_window import graphviz_svg,GraphvizWindow
    from atlantis.plots import network_dot
    svg=graphviz_svg(network_dot(yeast))
    assert b'<svg' in svg and b'Cln3' in svg
    w=GraphvizWindow(svg);w.show();qtapp.processEvents();w.fit()
    assert w.renderer.isValid() and w.grab().save(str(tmp_path/'graphviz.png'))
    w.close()


@pytest.mark.parametrize('extension',['png','jpg','tiff','pdf'])
def test_svg_figure_exports(qtapp,yeast,tmp_path,monkeypatch,extension):
    from atlantis.graphviz_window import graphviz_svg,GraphvizWindow
    from atlantis.plots import network_dot
    w=GraphvizWindow(graphviz_svg(network_dot(yeast)));path=tmp_path/('network.'+extension)
    monkeypatch.setattr(W.QFileDialog,'getSaveFileName',lambda *a,**k:(str(path),''))
    monkeypatch.setattr(W.QInputDialog,'getInt',lambda *a,**k:(100,True))
    w.export();assert path.exists() and path.stat().st_size>1000;w.close()

def test_gui_three_analyses_export_and_reopen(qtapp, monkeypatch, tmp_path):
    from atlantis.io import save_network
    from atlantis.model import Network
    from atlantis.experiments import JobStore, execute
    import atlantis.quantum_ui as quantum_ui

    network = Network(['Signal'], weights=[[1]], name='Workflow')
    path = tmp_path / 'network.json'
    save_network(network, path)
    store = JobStore(tmp_path / 'quantum.sqlite')
    monkeypatch.setattr(quantum_ui, 'execute',
                        lambda net, settings, progress, cancel: execute(net, settings, progress, cancel, store))
    failures = []
    monkeypatch.setattr('atlantis.gui.show_warning', lambda *args: failures.append(args[-1]))
    monkeypatch.setattr(W.QMessageBox, 'information', lambda *args: None)

    def wait(window):
        deadline = time.monotonic() + 40
        while window.job.isRunning() and time.monotonic() < deadline:
            qtapp.processEvents()
            time.sleep(.01)
        qtapp.processEvents()
        assert not window.job.isRunning() and not failures

    window = Application()
    window.show()
    monkeypatch.setattr(window, 'file', lambda *args: str(path))
    window.open_network()
    window.states = np.array([[0], [1]], dtype=np.uint8)
    for probabilistic in (False, True):
        window.analysis_menu(probabilistic)
        window.dialogs[-1].controls['Ok'].click()
        wait(window)
    labels = [label.text() for dialog in window.windows for label in dialog.findChildren(W.QLabel)]
    assert any('Exact classical result' in label for label in labels)
    assert any('Probabilistic flux estimate' in label for label in labels)
    window.quantum_analysis()
    quantum = window.dialogs[-1]
    quantum.engine.setCurrentIndex(quantum.engine.findData('aer'))
    quantum.launch()
    wait(window)
    assert len(quantum.result['cycles']) == 2
    assert 'Classical coverage audit certified completeness' in quantum.scientific_status.text()
    original = quantum.result
    quantum.complete({**original, 'status':'complete_qpe_heuristic'})
    assert 'No completeness certificate' in quantum.scientific_status.text()
    quantum.complete({**original, 'status':'inconclusive_counting'})
    assert 'Additional attractors may exist' in quantum.scientific_status.text()
    quantum.fields['max_qubits'].setValue(1)
    assert not quantum.check()['eligible']
    assert 'No circuit was executed' in quantum.scientific_status.text()
    quantum.complete(original)
    quantum.plot()
    assert window.windows
    monkeypatch.setattr(W.QFileDialog, 'getExistingDirectory', lambda *args: str(tmp_path))
    window.export_results()
    window.close()

    reopened = Application()
    reopened.show()
    monkeypatch.setattr(W.QFileDialog, 'getExistingDirectory',
                        lambda *args: str(tmp_path / network.name))
    reopened.open_results()
    assert set(reopened.results[network.name]) == {'deterministic', 'probabilistic'}
    assert len(reopened.results[network.name]['deterministic'].attractors) == 2
    assert JobStore(store.path).list()[0]['status'] == 'finished'
    reopened.close()

def test_ibm_dialog_mock_controls(qtapp, monkeypatch):
    from types import SimpleNamespace
    from atlantis.expressions import from_expressions

    window=Application()
    window.set_network(from_expressions({'signal':'signal'}))
    window.quantum_analysis()
    analysis=window.dialogs[-1]
    events=[]
    def result(job):
        if job == 'missing-job':
            raise RuntimeError('Could not retrieve IBM measurements')
        return {'1010': 128}
    analysis.account=SimpleNamespace(
        connect=lambda token,instance: events.append(('connect',token,instance)),
        backends=lambda:[{'name':'offline-test-backend','qubits':16}],
        status=lambda job:'DONE',
        result=result,
        cancel=lambda job:events.append(('cancel',job)),
        disconnect=lambda:events.append(('disconnect',)))
    def exercise(dialog):
        edits=dialog.findChildren(W.QLineEdit)
        buttons={b.text():b for b in dialog.findChildren(W.QPushButton)}
        token=next(field for field in edits if field.echoMode()==W.QLineEdit.Password)
        normal=[field for field in edits if field is not token]
        token.setText('synthetic-token')
        normal[0].setText('test-instance')
        buttons['Connect / discover QPUs'].click()
        assert token.text()=='' and analysis.backend_name=='offline-test-backend'
        normal[1].setText('offline-job')
        status=dialog.findChild(W.QPlainTextEdit)
        buttons['Retrieve provider status'].click()
        assert status.toPlainText()=='DONE'
        buttons['Retrieve completed measurements'].click()
        assert '1010' in status.toPlainText()
        normal[1].setText('missing-job')
        buttons['Retrieve completed measurements'].click()
        assert 'Could not retrieve IBM measurements' in status.toPlainText()
        normal[1].setText('offline-job')
        buttons['Cancel provider job'].click()
        buttons['Disconnect'].click()
        assert analysis.backend_name==''
        return 0
    monkeypatch.setattr(W.QDialog,'exec',exercise)
    analysis.ibm()
    assert events==[('connect','synthetic-token','test-instance'),('cancel','offline-job'),('disconnect',)]
    window.close()


@pytest.mark.parametrize('wait_expired', [False, True])
def test_quantum_worker_failure_is_written_to_output(qtapp, wait_expired):
    from atlantis.expressions import from_expressions
    from atlantis.quantum.hardware import ProviderWaitExpired

    window = Application()
    window.set_network(from_expressions({'signal': 'signal'}))
    window.quantum_analysis()
    analysis = window.dialogs[-1]

    def fail(progress, cancel):
        if wait_expired:
            raise ProviderWaitExpired('ATLANTIS stopped waiting for IBM job test-id.')
        raise RuntimeError('Example worker failure')

    window.start_job(fail, analysis.complete, analysis, on_error=analysis.show_error)
    assert window.job.wait(5000)
    qtapp.processEvents()
    output = analysis.output.toPlainText()
    if wait_expired:
        assert 'IBM wait ended\nATLANTIS stopped waiting for IBM job test-id.' in output
        assert 'Traceback' not in output
    else:
        assert 'Example worker failure' in output
    window.close()
