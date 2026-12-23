"""Microbenchmark exact unitary fusion and CUDA Graph gate submission."""
import argparse
import json
from pathlib import Path
from time import perf_counter

import numpy as np


def probe():
    import cupy as cp
    from cuquantum import ComputeType, cudaDataType
    from cuquantum.bindings import custatevec as cvs
    from qiskit import QuantumCircuit
    from qiskit.quantum_info import Operator

    width, count, groups = 10, 128, 15
    dtype, compute = cudaDataType.CUDA_C_64F, ComputeType.COMPUTE_64F
    stride = 1 << width
    stream = cp.cuda.Stream(non_blocking=True)
    handle = cvs.create()
    cvs.set_stream(handle,stream.ptr)
    block = QuantumCircuit(3)
    block.cx(0, 1)
    block.ccx(0, 1, 2)
    block.x(0)
    random = np.random.default_rng(411)
    host = random.normal(size=(count,stride))+1j*random.normal(size=(count,stride))
    host /= np.linalg.norm(host,axis=1,keepdims=True)
    result = {}
    try:
        with stream:
            initial = cp.asarray(host)
            vector = cp.empty_like(initial)
            x = cp.asarray([[0,1],[1,0]],dtype=cp.complex128)
            matrix = cp.asarray(Operator(block).data,order="C")
            gates = [(x,(1,),(0,)), (x,(2,),(0,1)), (x,(0,),())]
            fused = [(matrix,(0,1,2),())]
            storage = max(cvs.apply_matrix_batched_get_workspace_size(
                handle,dtype,width,count,stride,cvs.MatrixMapType.BROADCAST,0,m.data.ptr,dtype,
                cvs.MatrixLayout.ROW,0,1,len(wires),len(controls),compute) for m,wires,controls in gates+fused)
            workspace = cp.empty(storage,dtype=cp.uint8)

            def apply(operations):
                for _ in range(groups):
                    for m,wires,controls in operations:
                        cvs.apply_matrix_batched(handle,vector.data.ptr,dtype,width,count,stride,
                            cvs.MatrixMapType.BROADCAST,0,m.data.ptr,dtype,cvs.MatrixLayout.ROW,0,1,
                            wires,len(wires),controls,0,len(controls),compute,workspace.data.ptr if storage else 0,storage)

            def trial(invoke):
                cp.copyto(vector, initial)
                stream.synchronize()
                before, after = cp.cuda.Event(), cp.cuda.Event()
                before.record(stream)
                start = perf_counter()
                invoke()
                submitted = perf_counter()
                after.record(stream)
                stream.synchronize()
                return dict(wall_seconds=perf_counter()-start, enqueue_seconds=submitted-start,
                            stream_seconds=cp.cuda.get_elapsed_time(before,after)/1000)

            trial(lambda: apply(gates))
            expected = vector.get(stream=stream)
            for name, invocation in (("separate",lambda: apply(gates)),("fused",lambda: apply(fused))):
                trial(invocation)
                samples = [trial(invocation) for _ in range(7)]
                error = float(np.max(np.abs(vector.get(stream=stream)-expected)))
                if error>1e-12:
                    raise RuntimeError("Gate matrix fusion changed complex amplitudes")
                result[name] = dict(samples=samples, max_amplitude_error=error)
            try:
                start = perf_counter()
                stream.begin_capture()
                try:
                    apply(gates)
                finally:
                    graph = stream.end_capture()
                capture_time = perf_counter()-start
                trial(lambda: graph.launch(stream))
                samples = [trial(lambda: graph.launch(stream)) for _ in range(7)]
                error = float(np.max(np.abs(vector.get(stream=stream)-expected)))
                if error>1e-12:
                    raise RuntimeError("Captured GPU gates changed complex amplitudes")
                result["graph"] = dict(status="complete",samples=samples,capture_seconds=capture_time,max_amplitude_error=error)
            except (cp.cuda.runtime.CUDARuntimeError, cvs.cuStateVecError) as error:
                result["graph"] = dict(status="rejected",reason=str(error))
    finally:
        cvs.destroy(handle)
    return dict(qubits=width,batch=count,blocks_per_trial=groups,backend="cuStateVec FP64",results=result)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("output",type=Path)
    args = cli.parse_args()
    args.output.write_text(json.dumps(probe(),indent=2)+"\n",encoding="utf-8")
