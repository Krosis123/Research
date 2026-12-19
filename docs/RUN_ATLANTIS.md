# Run ATLANTIS

## Windows setup

Install Git and Python 3.12 with the Python launcher, then run these commands in PowerShell from the directory where you want the project. The setup installs the packages in a project-local virtual environment.

```powershell
git clone --branch local-gpu-scaling https://github.com/Krosis123/Research.git ATLANTIS
Set-Location ATLANTIS\ATLANTIS_Python
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run_atlantis.py
```

For subsequent launches, run the last command from the same directory. The desktop and classical example run without a GPU.

## Try the yeast model

1. Open **Generate Network** and choose the weighted network option.
2. Browse to `examples/Case Study 1/Input Files/NetworkFile.csv` and load it.
3. Open **Deterministic Analysis**, generate all 2,048 initial states, and set the search duration to 200.
4. Run the analysis. The bundled model yields seven attractors under these settings. You can then visualize or export the results.

For a command-line run with the bundled cell-fate rules, use the following command from `ATLANTIS_Python`.

```powershell
.\.venv\Scripts\python.exe -m atlantis.cli "examples/Case Study 1/Input Files/NetworkFile.csv" --fates "examples/Case Study 1/Input Files/Cell Fate Determination Logic.csv" --duration 200 --output results\yeast
```

## Review the desktop preview

Clone the [desktop-ui branch](https://github.com/Krosis123/Research/tree/desktop-ui) into its own folder to test the redesigned interface.

```powershell
git clone --branch desktop-ui https://github.com/Krosis123/Research.git ATLANTIS-desktop
```

Run the same environment and launch commands from `ATLANTIS-desktop\ATLANTIS_Python`. The preview provides **Load yeast example** directly from the main window. See the branch’s [desktop testing guide](https://github.com/Krosis123/Research/blob/desktop-ui/ATLANTIS_Python/docs/DESKTOP_TESTING.md) for a short walkthrough.

## Optional GPU research

The GPU setup uses WSL2, an NVIDIA GPU, and separate simulator environments. For interactive BNET runs, use the desktop preview checkout. The original benchmarks ran on an RTX 4060 Laptop GPU. [BNET setup and commands](https://github.com/Krosis123/Research/blob/desktop-ui/ATLANTIS_Python/docs/BNET_EXECUTION.md) · [Benchmark reproduction](https://github.com/Krosis123/Research/blob/d63a001/ATLANTIS_Python/docs/final-quantum-audit/REPRODUCTION.md)
