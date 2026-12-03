"""A timed serial whole-job replay, including decode, material, native geometry and eight Cycles views."""

from pathlib import Path
import subprocess, sys
from trial import read
from study import CLI, BLENDER


def run(src, target, folder, n, method):
    lab = Path(__file__).resolve().parent

    def py(script, *args):
        subprocess.run([sys.executable, lab / script, *args], check=True)

    if method == "lattice":
        py("trial.py", target, target, folder, n, n, "3", "3", "--strategy", "lattice")
        py("analyze.py", target, target, folder, folder / "qa.json")
        py("verify_lattice.py", target, src, folder)
        py("verify_lattice.py", target, src, folder, "--clean")
    else:
        py("trial.py", src, target, folder, n, "512", "3", "3")
        py("analyze.py", src, target, folder, folder / "qa.json")
        stage = folder / "stage"
        out = stage / (
            "candidate.glb" if read(stage / "cast.json")["accepted_mapping"] else "diagnostic-only.glb"
        )
        for command in ("quality", "intersections"):
            with (folder / (command + ".json")).open("w") as f:
                proc = subprocess.run([CLI, command, target, out], stdout=f)
            if proc.returncode not in (0, 4):
                raise ValueError(command)
        subprocess.run(
            [
                sys.executable,
                "tools/visual_qa.py",
                "--blender",
                BLENDER,
                "--size",
                "256",
                "--source",
                src,
                "--candidate",
                out,
                "--out",
                folder / "render",
            ],
            check=True,
        )


if __name__ == "__main__":
    run(*map(Path, sys.argv[1:4]), *sys.argv[4:])
