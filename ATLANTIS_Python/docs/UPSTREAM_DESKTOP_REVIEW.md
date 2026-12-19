# BIRL ATLANTIS desktop review

The reference was [BIRL/ATLANTIS at `6b88ab3`](https://github.com/BIRL/ATLANTIS/tree/6b88ab31d9a9fd531e5c21831a47e4fc07115491) under MATLAB R2016a, the release named in the upstream project instructions. The review opened the actual GUIDE menus and ran the original analysis, plotting, and export functions. File-selection and confirmation dialogs were supplied through the MATLAB harness. [Upstream methods paper](https://doi.org/10.1038/s41598-018-22031-3)

| Original workflow | Observed result |
|---|---|
| Weighted import, complete state generation, deterministic analysis, and result export | Yeast used all 2,048 states and found seven fixed points. Stationary G1 had the largest basin, 86.1328125%. The export included complete, average, and stratified attractor tables. |
| Rules-based deterministic analysis | The two-variable test found two period-two cycles with basin shares of 0.5 each. |
| Probabilistic pruning, mapped trajectory, and export | The yeast run used 242 states. It yielded probabilities at the 200-step limit and did not record a convergence step. Trajectory mapping worked when its input state list matched the probability rows. The probability export succeeded after preparing state fate labels as the GUIDE menu does. |
| Landscape options | The original rendered basin-size, probability, potential-energy, and cell-fate plots. Its default displayed smoothing level is 8 and the callback uses exponent 17. The menus offer Naive Random and Sammon projection, color schemes, annotations, tooltips, grouping of cyclic attractors, and figure export format and resolution. |
| Network sketches | Both Graphviz and BioGraph drew yeast. BioGraph accepted the 201-node case-study topology with 744 links. Its legacy viewer did not supply a regular MATLAB figure handle for scripted PNG export. The large example has 17 missing rule files, so this was a topology test only. |
| Network modification | The published p53 example's Nutlin link-mutation file was accepted. A 256-start deterministic pilot found four attractors. The sample does not establish the full basin sizes. |

## Desktop fixes from the comparison

- The state generator enables the sample-size field when **Random Sampling** is selected. **Find Transient States** enables the trajectory-bounds picker.
- **Visualize Results** enables the projection, title, color, annotation, and export controls for the chosen plots. Energy levels use the original callback's odd-exponent mapping.
- **Network → Sketch Network** uses a compact circle-and-link layout for networks with 100 or more nodes. It can run before any analysis, retains isolated nodes, and shows names on hover. The layout runs in a background job.
- **Open Saved Results** accepts both the export directory and its parent. It restores classified cell fates and trajectory indices from Python desktop exports. An unclassified run opens without a cell-fate treemap.

The desktop rerun matched all seven fresh upstream yeast attractor states, their fate labels, and their basin shares within the precision of the upstream CSV. It also rendered the energy landscape with the original exponent and sketched all 201 case-study variables and 744 links from the same source files.

The review exercised one representative path through each of the core analysis and visualization workflows. The original Sammon controls were inspected. Full Sammon convergence, all case-study configurations, and MATLAB serialized session import were outside this run.

## Reproduce the upstream review

Check out the upstream commit above into a separate folder. The harness needs `Toolbox` and `Sample Data/Case Study 1` through `Case Study 3`. Use a writable checkout because the original toolbox writes to its session and output folders. Start MATLAB R2016a with the Image Processing and Bioinformatics toolboxes available and the Graphviz executable on its PATH. From MATLAB, add this checkout's `ATLANTIS_Python/tools` directory to the path and run the harness with an existing output directory.

```matlab
matlab_desktop_review('C:/path/to/BIRL-ATLANTIS', 'C:/path/to/review-output')
```

Capture the MATLAB command window or launch with `-logfile` to retain the check results. The harness writes the original landscapes and Graphviz image as PNGs and keeps original result tables under the chosen output directory.
