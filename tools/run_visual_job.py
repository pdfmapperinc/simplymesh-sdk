"""Run the native worker with the same optional Cycles provider as the extension."""
import argparse
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"blender_addon"))
from process import VisualHost


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--worker", required=True, type=Path)
    parser.add_argument("--blender", required=True, type=Path)
    parser.add_argument("input", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--levels", type=int, choices=range(1,5),default=4)
    parser.add_argument("--ratio", type=float)
    parser.add_argument("--collapse-policy", choices=["combined","map-only","guard-only","halo"])
    parser.add_argument("--lod-strategy", choices=["independent","staged"])
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="assetopt-visual-") as temporary:
        scratch = Path(temporary)
        host = VisualHost(scratch,args.blender.resolve(),ROOT/"blender_headless"/"visual_qa.py")
        cmd = [args.worker.resolve(),"optimize",args.input.resolve(),"--out",args.out.resolve(),"--levels",str(args.levels),
               "--visual-channel",host.channel,"--cancel-file",scratch/"cancel"]
        if args.ratio is not None:
            cmd += ["--ratio",str(args.ratio)]
        if args.collapse_policy:
            cmd += ["--collapse-policy", args.collapse_policy]
        if args.lod_strategy:
            cmd += ["--lod-strategy", args.lod_strategy]
        with subprocess.Popen(cmd,stdin=subprocess.DEVNULL) as worker:
            try:
                while worker.poll() is None:
                    host.poll()
                    time.sleep(0.04)
                if worker.returncode not in (0,2) and host.log.exists():
                    print(host.log.read_bytes()[-2000:].decode(errors="replace"),file=sys.stderr)
                return worker.returncode
            finally:
                host.close()
                if worker.poll() is None:
                    (scratch/"cancel").touch()
                    try:
                        worker.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        worker.kill()


if __name__ == "__main__":
    sys.exit(main())
