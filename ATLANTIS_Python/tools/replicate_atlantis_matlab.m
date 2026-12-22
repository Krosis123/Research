function replicate_atlantis_matlab(inputFile, outputFile, mode, duration)
% Benchmark the unmodified ATLANTIS 2.0.0 engine in MATLAB R2016a.
root = fileparts(fileparts(mfilename('fullpath')));
addpath(genpath(fullfile(root, 'reference', 'Toolbox')));
set(0,'DefaultFigureVisible','off');
maxNumCompThreads(1);
payload = load(inputFile);
clock = tic;
n = NetworkDataStructure;
n.NodeNames = payload.names;
n.NodeCount = numel(payload.names);
n.NetworkStateList = double(payload.states);
n.AttractorSearchDuration = duration;
if isfield(payload,'weights')
    n.NetworkType = 'WeightsBased';
    n.EdgeWeights = payload.weights;
    n.BasalValues = payload.basal(:);
else
    n.NetworkType = 'RulesBased';
    n.SourceNodeIndices = payload.sources;
    n.TargetNodeIndices = num2cell((1:n.NodeCount)');
    n.NodeUpdateLogic = payload.rules;
end
[folder, file, extension] = fileparts(payload.fate_path);
ok = parse_CellFateLogic(n, [file extension], folder);
assert(logical(ok), 'Could not load original cell fate rules');
input_setup_seconds = toc(clock);
status = 'complete';
message = '';
starts = size(n.NetworkStateList,1);
wall_seconds = NaN;
attractor_table = {};
cell_fate = {};
resolved = NaN;
probabilities = [];
probability_states = [];
trajectory = [];
iterations = NaN;
cpu = cputime;
try
    clock = tic;
    switch mode
        case 'deterministic'
            if strcmp(n.NetworkType,'WeightsBased')
                ok = deterministicEngine_WeightsBased(n,1);
            else
                ok = deterministicEngine_RulesBased(n,1);
            end
            assert(logical(ok), 'The historical deterministic kernel returned failure');
            ok = classify_Attractors(n);
            assert(logical(ok), 'The historical fate classifier returned failure');
            attractor_table = n.AttractorTable;
            cell_fate = n.CellFateLandscape;
            if strcmp(n.NetworkType,'RulesBased')
                resolved = numel(n.AttractorList);
            else
                resolved = starts;
            end
        otherwise
            assert(strcmp(n.NetworkType,'WeightsBased'), 'Historical probability kernel requires weights');
            if strcmp(mode,'archived')
                assert(~isempty(payload.archived), 'Missing archived probability states');
                n.NetworkStateList = double(payload.archived);
            end
            if ~strcmp(mode,'prune')
                assert(8 * size(n.NetworkStateList,1)^2 <= 4*1024^3, ...
                    'Dense transition output alone exceeds the 4 GiB cap');
            end
            n.Noise = 5;
            n.DegradationConstant = .001;
            n.TimeSteps = 1000;
            n.ErrorThreshold = 1e-7;
            n.PruneStateSpace = double(strcmp(mode,'prune'));
            assert(logical(find_StateTransitionProbabilities(n,1)), 'Transition stage failed');
            assert(logical(find_SteadyStateProbabilities(n,1)), 'Probability iteration failed');
            probabilities = n.SteadyStateProbabilities;
            iterations = n.SteadyStateTimeStep;
            if strcmp(mode,'prune')
                probability_states = n.PrunnedStateSpacePA;
            else
                probability_states = n.NetworkStateList;
                if ~isempty(payload.bounds)
                    n.TrajectoryBounds = importdata(payload.bounds);
                    if logical(map_Trajectory(n))
                        trajectory = n.Trajectory{3};
                    end
                end
            end
    end
    wall_seconds = toc(clock);
catch e
    status = 'failed_or_censored';
    message = getReport(e);
    wall_seconds = toc(clock);
end
cpu_seconds = cputime-cpu;
matlab_version = version;
save(outputFile,'input_setup_seconds','wall_seconds','cpu_seconds','mode','starts', ...
    'status','message','matlab_version','attractor_table','cell_fate','resolved', ...
    'probabilities','probability_states','trajectory','iterations','-v7');
close all force;
end
