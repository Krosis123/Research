function benchmark_matlab_cases(inputFile, outputFile, duration)
% Matched clocks around the unmodified original deterministic analysis.
worker = tic;
root = fileparts(fileparts(mfilename('fullpath')));
addpath(genpath(fullfile(root, 'reference', 'Toolbox')));
set(0,'DefaultFigureVisible','off');
maxNumCompThreads(1);
payload = load(inputFile);
starts = size(payload.states,1);
status = 'complete';
message = '';
analysis_seconds = nan(1,2);
setup_seconds = nan(1,2);
resolved = nan(1,2);
attractor_tables = cell(1,2);
try
    for pass = 1:2
        setup = tic;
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
        if ~isempty(payload.fate_path)
            [folder, file, extension] = fileparts(payload.fate_path);
            assert(logical(parse_CellFateLogic(n, [file extension], folder)), 'Original fate logic could not be loaded');
        end
        setup_seconds(pass) = toc(setup);
        analysis = tic;
        if strcmp(n.NetworkType,'WeightsBased')
            ok = deterministicEngine_WeightsBased(n,1);
        else
            ok = deterministicEngine_RulesBased(n,1);
        end
        assert(logical(ok), 'Original deterministic engine returned failure');
        if ~isempty(payload.fate_path)
            assert(logical(classify_Attractors(n)), 'Original fate classifier returned failure');
        end
        attractor_tables{pass} = n.AttractorTable;
        if strcmp(n.NetworkType,'RulesBased')
            resolved(pass) = numel(n.AttractorList);
        else
            resolved(pass) = starts;
        end
        analysis_seconds(pass) = toc(analysis);
        if pass == 1
            end_to_end_cold_seconds = toc(worker);
            % Preserve the measured cold pass if the warm pass reaches the process cap.
            save(outputFile,'analysis_seconds','setup_seconds','resolved','status','message', ...
                 'end_to_end_cold_seconds','starts','attractor_tables','-v7');
        end
    end
catch e
    status = 'failed';
    message = getReport(e);
end
if ~exist('end_to_end_cold_seconds','var')
    end_to_end_cold_seconds = toc(worker);
end
worker_seconds = toc(worker);
save(outputFile,'analysis_seconds','setup_seconds','resolved','status','message', ...
     'end_to_end_cold_seconds','worker_seconds','starts','attractor_tables','-v7');
close all force;
end
