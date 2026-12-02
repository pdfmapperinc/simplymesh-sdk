"""Isolated child per case and method for peak RSS and runtime measurement."""
import argparse
import json
import os
from pathlib import Path
try:
    import resource
except ImportError:
    resource = None  # RSS unavailable on this host
import subprocess
import sys
import time
from corpus import CASES
from reconstruct import generate, WRAPS
from evaluate import evaluate, LIMITS
from mesh_io import save


def run_case(directory, out, method, probe, cli):
    src=directory/"input.glb"
    start=time.monotonic()
    generate(src,out,method,probe)
    child_peak=resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss if resource else None
    elapsed=time.monotonic()-start
    qa=evaluate(src,directory/"oracle/truth.glb",json.loads((directory/"oracle/labels.json").read_text()),
                out/"candidate.glb",cli)
    scale=1 if sys.platform=="darwin" else 1024
    qa.update(method=method,generation_seconds=elapsed,total_seconds=time.monotonic()-start,
              parent_peak_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*scale if resource else None,
              native_generation_peak_bytes=child_peak*scale if child_peak is not None else None)
    save(out/"evaluation.json",qa)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("corpus",type=Path);p.add_argument("output",type=Path)
    p.add_argument("--split",choices=["development","validation"],required=True)
    p.add_argument("--probe",type=Path,required=True);p.add_argument("--cli",type=Path,required=True)
    p.add_argument("--one",nargs=2)
    a=p.parse_args()
    if a.one:
        name,method=a.one
        run_case(a.corpus/a.split/name,a.output/a.split/name/method,method,a.probe.resolve(),a.cli.resolve())
    else:
        from concurrent.futures import ThreadPoolExecutor
        def dispatch(pair):
            subprocess.run([sys.executable,__file__,*sys.argv[1:],"--one",*pair],check=True,timeout=210,
                           env=dict(os.environ,OPENBLAS_NUM_THREADS="1",VECLIB_MAXIMUM_THREADS="1"))
        with ThreadPoolExecutor(max_workers=3) as ex:
            list(ex.map(dispatch,[(name,method) for name in CASES for method in ["patch",*WRAPS]]))
        print(a.split,len(CASES)*(len(WRAPS)+1),"cases evaluated",flush=True)
