function matlab_desktop_review(source, output)
% Run the upstream GUIDE app and representative workflows in an isolated session.
toolbox = fullfile(source, 'Toolbox');
samples = fullfile(source, 'Sample Data');
addpath(genpath(toolbox));
cd(toolbox);
set(0, 'DefaultFigureVisible', 'off');
fprintf('MATLAB %s\nSource: %s\n', version, source);

main = ATLANTIS;
cleanup = onCleanup(@() delete(allchild(0))); %#ok<NASGU>
% GUIDE's JavaFrame is only realized for a visible figure. Put it off-screen.
position = get(main, 'Position');
position(1:2) = [-2*position(3), -2*position(4)];
set(main, 'Position', position, 'Visible', 'on');
drawnow;
describe_menu(main);
menu = GenerateNetwork;
describe_menu(menu);
delete(menu);

yeast = NetworkDataStructure;
yeast.NetworkType = 'WeightsBased';
inputs = fullfile(samples, 'Case Study 1', 'Input Files');
assert(logical(parse_NetworkFile(yeast, 'NetworkFile.csv', inputs)));
yeast.FileName = 'Yeast - ';
yeast.ResultFolderName = [fullfile(output, 'Results'), filesep];
mkdir(yeast.ResultFolderName);
set(0, 'UserData', yeast);
setappdata(0, 'NetworkfileName', 'Yeast');
updateGraphics;
for name = {'ModifyNetwork', 'NetworkSketchingOptions', 'GraphVizMenu', ...
            'GenerateStates', 'DeterministicAnalysisMenu', 'ProbabilisticAnalysisMenu'}
    try
        menu = feval(name{1});
        describe_menu(menu);
        delete(menu);
    catch err
        fprintf('MENU %s: %s\n', name{1}, err.message);
    end
end

generate_StatesCombinations(yeast);
yeast.AttractorSearchDuration = 200;
assert(logical(deterministicEngine_WeightsBased(yeast, 1)));
fprintf('YEAST DA starts=%d attractors=%d largest_basin=%.12f\n', ...
        size(yeast.NetworkStateList, 1), size(yeast.AttractorTable, 1), max(cell2mat(yeast.AttractorTable(:, 3))));
[ok, ~] = parse_CellFateLogic(yeast, 'Cell Fate Determination Logic.csv', inputs);
assert(logical(ok) && logical(classify_Attractors(yeast)));
disp(yeast.AttractorTable(:, 2:end));
fprintf('YEAST DA export=%d\n', save_DeterministicAnalysisResults(yeast));

yeast.Noise = 5;
yeast.DegradationConstant = .001;
yeast.TimeSteps = 200;
yeast.ErrorThreshold = 1e-7;
yeast.PruneStateSpace = 1;
assert(logical(find_StateTransitionProbabilities(yeast, 1)));
assert(logical(find_SteadyStateProbabilities(yeast, 1)));
% The GUIDE menu prepares fate labels before the PA engine/export callbacks.
fateInputs = num2cell(yeast.NetworkStateList(:, yeast.OutputNodesIndices), 2);
yeast.AssociatedCellFates = cellfun(@(row) associate_CellFates(yeast.CellFateDeterminationLogic, ...
                                     row, numel(yeast.UniqueCellFates)), fateInputs);
fprintf('YEAST PA states=%d convergence_step=%s\n', size(yeast.PrunnedStateSpacePA, 1), ...
        mat2str(yeast.SteadyStateTimeStep));
trace = copy(yeast);
trace.NetworkStateList = trace.PrunnedStateSpacePA;
[~, order] = sort(trace.SteadyStateProbabilities, 'descend');
trace.TrajectoryBounds = trace.NetworkStateList(order([1, 3]), :);
fprintf('YEAST PA mapped_trajectory=%d\n', map_Trajectory(trace));
fprintf('YEAST PA export=%d\n', save_ProbabilisticAnalysisResults(yeast));

try
    menu = VisualizeResultsMenu;
    describe_menu(menu);
    settings = guidata(menu);
    set(settings.CheckBasinValues, 'Value', 1);
    set(settings.CheckPELandscape, 'Value', 1);
    set(settings.CheckProbabilityLandscape, 'Value', 1);
    set(settings.CheckTreeMap, 'Value', 1);
    set(settings.ExportAttractorLandscape, 'Value', 0);
    set(settings.ExportTreeMap, 'Value', 0);
    set(settings.NaiveProjection, 'Value', 1);
    set(settings.SammonProjection, 'Value', 0);
    set(settings.GroupCyclicAttractors, 'Value', 0);
    VisualizeResultsMenu('Plot_Callback', settings.Plot, [], settings);
    fprintf('PLOT default exponent=%d, types=%s\n', ...
            yeast.AttractorLandscapePlottingOptions.noiseReductionFactor, yeast.AttractorLandscapePlottingOptions.plotTypes);
    message = generate_AttractorLandscape;
    fprintf('LANDSCAPES status=%s\n', message);
    message = generate_CellFateLandscape;
    fprintf('TREEMAP status=%s\n', message);
    figures = findall(0, 'Type', 'figure');
    for i = 1:numel(figures)
        if ~isempty(findobj(figures(i), 'Type', 'surface')) || ~isempty(findobj(figures(i), 'Type', 'patch'))
            fprintf('PLOT figure=%s\n', get(figures(i), 'Name'));
            print(figures(i), fullfile(output, sprintf('upstream-plot-%02d.png', i)), '-dpng', '-r100');
        end
    end
catch err
    fprintf('LANDSCAPE ERROR %s\n', getReport(err));
end

try
    setappdata(0, 'SketchingOptions', struct('Engine', 'Dot', 'FigureBackground', 'White', ...
              'PlotTitle', 'Yeast', 'ShowLabels', 1));
    assert(logical(generateDotFile(yeast)));
    path = [yeast.ResultFolderName, strrep(yeast.FileName, ' - ', filesep)];
    [ok, figure] = sketchGraphUsingGraphViz({'DotFile.dot', path});
    fprintf('GRAPHVIZ result=%d\n', ok);
    if ok
        print(figure, fullfile(output, 'upstream-graphviz.png'), '-dpng', '-r100');
    end
catch err
    fprintf('GRAPHVIZ ERROR %s\n', getReport(err));
end

try
    [ok, figure, sketch] = sketchGraphUsingBiograph(yeast);
    fprintf('BIOGRAPH yeast result=%d nodes=%d renderer_nodes=%d ordinary_figure=%d\n', ...
            ok, yeast.NodeCount, numel(sketch.Nodes), ishghandle(figure));
    if ok && ishghandle(figure)
        print(figure, fullfile(output, 'upstream-biograph.png'), '-dpng', '-r100');
    end
catch err
    fprintf('BIOGRAPH ERROR %s\n', getReport(err));
end

rules = NetworkDataStructure;
rules.NetworkType = 'RulesBased';
rules.NodeNames = {'A', 'B'};
rules.NodeCount = 2;
rules.SourceNodeIndices = {1; 2};
rules.TargetNodeIndices = {1; 2};
rules.NodeUpdateLogic = {[1; 0]; [0; 1]};
rules.NetworkStateList = [0 0; 0 1; 1 0; 1 1];
rules.AttractorSearchDuration = 200;
assert(logical(deterministicEngine_RulesBased(rules, 1)));
fprintf('RULES DA attractors=%d periods=%s basins=%s\n', size(rules.AttractorTable, 1), ...
        mat2str(cellfun(@(rows) size(rows, 1), rules.AttractorTable(:, 1))'), ...
        mat2str(cell2mat(rules.AttractorTable(:, 3))'));

try
    p53 = NetworkDataStructure;
    p53.NetworkType = 'WeightsBased';
    inputs = fullfile(samples, 'Case Study 2', 'Input Files');
    assert(logical(parse_NetworkFile(p53, 'Control_MCF7 (0).csv', ...
                   fullfile(inputs, 'Network files', 'DNA Damge OFF'))));
    baseline = p53.BasalValues;
    assert(logical(addMutations_WeightsBased(p53, fullfile(inputs, 'Mutation Files'), 'Nutlin.csv')));
    starts = rng;
    rng(17);
    p53.NetworkStateList = double(rand(256, p53.NodeCount) >= .5);
    rng(starts);
    p53.AttractorSearchDuration = 200;
    assert(logical(deterministicEngine_WeightsBased(p53, 1)));
    fprintf('P53 mutation changed_basals=%d starts=256 attractors=%d\n', ...
            nnz(p53.BasalValues ~= baseline), size(p53.AttractorTable, 1));
catch err
    fprintf('P53 ERROR %s\n', getReport(err));
end

try
    details = fullfile(samples, 'Case Study 3', 'Input Files', 'Network Details');
    large = NetworkDataStructure;
    large.NetworkType = 'RulesBased';
    large.NodeNames = importdata(fullfile(details, 'Node List.txt'));
    large.NodeCount = numel(large.NodeNames);
    adjacency = zeros(large.NodeCount);
    missing = 0;
    for target = 1:large.NodeCount
        table = fullfile(details, 'Boolean logic for nodes', [large.NodeNames{target}, '.txt']);
        if exist(table, 'file') ~= 2
            missing = missing+1;
            continue;
        end
        data = importdata(table);
        [matched, regulators] = ismember(lower(data.textdata(1:end-1)), lower(large.NodeNames));
        assert(all(matched));
        adjacency(regulators, target) = 1;
    end
    large.InteractionMatrix = adjacency;
    [ok, figure] = sketchGraphUsingBiograph(large);
    fprintf('BIOGRAPH large result=%d nodes=%d links=%d absent_rules=%d (topology only)\n', ...
            ok, large.NodeCount, nnz(adjacency), missing);
    if ok && ishghandle(figure)
        print(figure, fullfile(output, 'upstream-large-biograph.png'), '-dpng', '-r100');
    end
catch err
    fprintf('LARGE BIOGRAPH ERROR %s\n', getReport(err));
end
fprintf('REVIEW FINISHED\n');
end

function describe_menu(menu)
controls = findall(menu, 'Type', 'uicontrol');
tags = get(controls, 'Tag');
fprintf('MENU %s: %s\n', get(menu, 'Tag'), strjoin(tags(~cellfun('isempty', tags)), ', '));
end
