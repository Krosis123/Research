@echo off
rem Strict GPU verification and benchmark of the 197-variable network.
cd /d "%~dp0"
wsl.exe -d Ubuntu --exec bash tools/run_strict_benchmark.sh %*
pause
