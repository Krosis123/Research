"""Run the demonstrated cuStateVec stack against the assigned GPU."""
import json
import sys


class GPUUnavailable(RuntimeError):
    pass


def memory_info():
    try:
        import cupy as cp
        if cp.cuda.runtime.getDeviceCount() != 1:
            raise GPUUnavailable("Expose exactly one CUDA device to this service")
        with cp.cuda.Device(0):
            return cp.cuda.runtime.memGetInfo()
    except (ImportError, OSError, RuntimeError) as error:
        raise GPUUnavailable(str(error)) from error


def probe():
    import numpy as np
    from ..quantum.bnet_engine import _device
    from ..quantum.native_batches import NativeBatches

    memory_info()
    if _device() is None:
        raise GPUUnavailable("The native engine requires readable nvidia-smi telemetry for GPU 0")
    with NativeBatches(memory_mib=64) as runner:
        probabilities = runner.run(np.array([0, 1]), 1, ((0, (), "x"),), (0,))
    if not np.array_equal(probabilities, [[0, 1], [1, 0]]):
        raise GPUUnavailable("CUDA smoke test did not return the expected state")
    import cupy as cp
    free, total = memory_info()
    aer_gpu = False
    try:
        from qiskit_aer import AerSimulator
        aer_gpu = "GPU" in AerSimulator().available_devices()
    except (ImportError, OSError, RuntimeError):
        pass
    weighted_cuda = False
    try:
        from ..model import Network
        from ..weighted_pa import weighted_cuda as run_weighted
        smoke = run_weighted(Network(["A"], [[1]], basal=[.25]), max_steps=1, memory_mib=16)
        weighted_cuda = (smoke.probabilities[1] > .9 and abs(smoke.probabilities.sum() - 1.) < 1e-12)
    except Exception as error:
        print(f"Weighted PA CUDA probe failed: {error}", file=sys.stderr)
    return dict(device=cp.cuda.runtime.getDeviceProperties(0)["name"].decode(),
                cuda_driver=cp.cuda.runtime.driverGetVersion(),
                cuda_runtime=cp.cuda.runtime.runtimeGetVersion(),
                native_available=True, direct_available=aer_gpu, weighted_cuda_available=bool(weighted_cuda),
                free_mib=free // 1024**2, total_mib=total // 1024**2)


if __name__ == "__main__":
    try:
        print(json.dumps(probe()))
    except Exception as error:
        print(f"CUDA startup check failed: {error}", file=sys.stderr)
        raise SystemExit(1)
