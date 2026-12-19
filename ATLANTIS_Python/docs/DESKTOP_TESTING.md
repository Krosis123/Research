# Test the desktop preview

Use the `desktop-ui` branch and run the Windows setup in the [installation guide](../../docs/RUN_ATLANTIS.md). The preview includes the application from the audited research branch.

## Yeast walkthrough

1. Open ATLANTIS and select **Load Yeast Example**. The Network panel should show an 11-node weighted model.
2. Select **Deterministic** and open **Generate States**. Generate all states, then use a search duration of 200. The analysis should report seven attractors.
3. Use **Visualize Results** to inspect a basin-size figure. Use **Export Results** to save the analysis, then reopen the exported folder with **Results → Open Saved Results**.
4. Use **Network → Sketch Network** to open a diagram. This uses the existing sketch workflow.

## Quantum analysis

Open **Quantum Analysis** after loading a model. **Setup** holds the backend, evolution steps, and shots. **Advanced** holds counting, resource limits, and provider options. Use **Check Plan** before launching. **Details** shows raw output, and the **Results** button offers comparison, plotting, and export once a run is available.

## BNET GPU discovery

Open **BNET GPU Discovery** directly from the main window. Choose a BNET file and specify any external inputs before checking the plan. **Advanced** holds the WSL distribution, compiler, sampling, and GPU memory controls. After running, the main window identifies the BNET result by its model name. **Visualize Results** shows the on and off states of the attractor, and **Export Results** saves the run as JSON. You can also save it from the discovery dialog with **Export JSON**. Use **Results → Open BNET Results JSON** to view a saved run. [GPU installation and sample commands](BNET_EXECUTION.md)
