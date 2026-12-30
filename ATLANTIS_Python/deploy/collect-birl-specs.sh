#!/bin/sh
# Read-only host inventory. Optional argument is the intended data directory.
set -u
data_path=${1:-.}

section() { printf '\n== %s ==\n' "$1"; }
report() {
    if command -v "$1" >/dev/null 2>&1; then
        "$@" 2>&1 || printf 'Check failed: %s\n' "$1"
    else
        printf 'Unavailable: %s\n' "$1"
    fi
}

section 'OS, kernel, CPU and memory'
grep -E '^(ID|VERSION_ID|PRETTY_NAME)=' /etc/os-release 2>/dev/null || true
report uname -srmo
report lscpu
report free -h
report getconf GNU_LIBC_VERSION
report df -hP "$data_path" /tmp

section 'NVIDIA devices and CUDA'
report nvidia-smi -L
report nvidia-smi --query-gpu=index,uuid,name,memory.total,memory.free,driver_version,compute_cap --format=csv
report nvidia-smi | sed -n '1,4p'
report nvcc --version
printf 'CUDA_VISIBLE_DEVICES=%s\n' "${CUDA_VISIBLE_DEVICES-<unset>}"
printf 'NVIDIA_VISIBLE_DEVICES=%s\n' "${NVIDIA_VISIBLE_DEVICES-<unset>}"
printf 'SLURM_JOB_GPUS=%s\n' "${SLURM_JOB_GPUS-<unset>}"

section 'Container and deployment tools'
report docker version --format 'client={{.Client.Version}} server={{.Server.Version}}'
report docker info --format 'default runtime={{.DefaultRuntime}} available runtimes={{json .Runtimes}}'
report nvidia-ctk --version
report nvidia-container-cli --version
report python3.12 --version
report python3 --version
report git --version
