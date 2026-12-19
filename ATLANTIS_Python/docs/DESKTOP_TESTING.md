# Test the desktop preview

Use the `desktop-ui` branch and run the Windows setup in the [installation guide](../../docs/RUN_ATLANTIS.md). The preview includes the application from the audited research branch.

## Yeast walkthrough

1. Open ATLANTIS and select **Load Yeast Example**. The Network panel should show an 11-node weighted model.
2. Select **Deterministic** and open **Generate States**. Generate all states, then use a search duration of 200. The analysis should report seven attractors.
3. Use **Visualize Results** to inspect a basin-size figure. Use **Export Results** to save the analysis, then reopen the exported folder with **Results → Open Saved Results**.
4. Use **Network → Sketch Network** to open a diagram. This uses the existing sketch workflow.

The landscape dialog enables projection, annotation, colors and figure export when you select a compatible plot. Select **Random Sampling** in **Generate States** to enter a sample size. In probabilistic analysis, **Find Transient States** enables the trajectory-bounds picker. You can reopen a classical run from its export folder or the parent folder and recover its saved cell fates and trajectory.

## Quantum analysis

Open **Quantum Analysis** after loading a model. **Setup** holds the backend, evolution steps, and shots. **Advanced** holds counting, resource limits, and provider options. Use **Check Plan** before launching. **Details** shows raw output, and the **Results** button offers comparison, plotting, and export once a run is available.

## BNET GPU discovery

Open **BNET GPU Discovery**, choose a model, and specify any required external inputs. **Advanced** holds the WSL distribution, compiler, sampling, and GPU memory controls. After a run, open **Visualize Results** for the attractor names, periods, and basin counts. Double-click a name to edit it. **Export Results** saves the edited names and the run data as JSON.

- **State Grid** shows all on and off variables for the selected attractor.
- **Regulatory Network** shows variables as circles and draws their connections. For a cycle, choose a phase to color the nodes by their state. Hover over a node to see its name. For an older JSON export, place the original BNET beside it or select the matching file when prompted.
- **Basin Landscape** plots the discovery starts and marks the attractors. Its height shows the share of sampled starts reaching each attractor, with unresolved starts included in the denominator. Older exports show bars from their recorded counts. Independent audits report a combined coverage bound separately.

Use **Results → Open BNET Results JSON** to view a saved run. [GPU installation and sample commands](BNET_EXECUTION.md)
