# Run ATLANTIS

## Windows setup

Install 64-bit Python 3.12 with the Python launcher. If you received a ZIP, extract it and open PowerShell in the extracted `ATLANTIS` folder. Run these commands to install and launch the desktop application.

```powershell
Set-Location .\ATLANTIS_Python
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run_atlantis.py
```

If you are downloading from GitHub, install Git and run the following from the directory where you want the project.

```powershell
git clone --branch desktop-ui https://github.com/Krosis123/Research.git ATLANTIS
Set-Location ATLANTIS\ATLANTIS_Python
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run_atlantis.py
```

For subsequent launches, run the last command from the same directory. The desktop and classical example run without a GPU.

## Try the yeast model

1. In the desktop preview, click **Load Yeast Example**. The older interface can load the weighted file at `examples/Case Study 1/Input Files/NetworkFile.csv` through **Generate Network**.
2. Open **Deterministic**, choose **Generate States → Exhaustive**, and set the search duration to 200.
3. Click **Run**. The bundled model yields seven attractors. The largest basin contains 1,764 of 2,048 states (86.13%).
4. Open **Visualize Results → Basin Size Landscape**. Peak heights represent basin shares. The default projection places states at random on the horizontal grid. Drag to rotate and release to restore the detailed rendering.

For a command-line run with the bundled cell-fate rules, use the following command from `ATLANTIS_Python`.

```powershell
.\.venv\Scripts\python.exe -m atlantis.cli "examples/Case Study 1/Input Files/NetworkFile.csv" --fates "examples/Case Study 1/Input Files/Cell Fate Determination Logic.csv" --duration 200 --output results\yeast
```

See the [desktop testing guide](../ATLANTIS_Python/docs/DESKTOP_TESTING.md) for the probabilistic analysis and result export workflows.

## Optional GPU research

The GPU setup uses WSL2, an NVIDIA GPU, and separate simulator environments. For interactive BNET runs, use the desktop preview checkout. The original benchmarks ran on an RTX 4060 Laptop GPU. [BNET setup and commands](https://github.com/Krosis123/Research/blob/desktop-ui/ATLANTIS_Python/docs/BNET_EXECUTION.md) · [Benchmark reproduction](https://github.com/Krosis123/Research/blob/d63a001/ATLANTIS_Python/docs/final-quantum-audit/REPRODUCTION.md)
