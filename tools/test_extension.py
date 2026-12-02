"""Install the packaged extension in isolated preferences and test it."""
import argparse
import os
import subprocess
import tempfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("blender", type=Path)
    parser.add_argument("zip", type=Path)
    parser.add_argument("--gui", action="store_true")
    args = parser.parse_args()

    test = Path(__file__).resolve().parents[1] / "tests" / "blender_test.py"
    with tempfile.TemporaryDirectory(prefix="assetopt-blender-") as directory:
        root = Path(directory)
        config = root / "blender"
        config.mkdir()
        scratch = root / "temp"
        scratch.mkdir()
        env = dict(os.environ, BLENDER_USER_RESOURCES=str(config), TMPDIR=str(scratch),
                   TEMP=str(scratch), TMP=str(scratch))
        blender = args.blender.resolve()
        subprocess.run([blender, "--background", "--command", "extension", "install-file", "-r",
                        "user_default", "--enable", args.zip.resolve()], env=env, check=True, timeout=60)
        flags = ["--background"] if not args.gui else []
        if args.gui:
            env["ASSETOPT_TEST_GUI"] = "1"
        output = root / "model results"
        process = subprocess.run(
            [blender, *flags, "--python-exit-code", "1", "--python", test, "--", output],
            env=env, capture_output=True, text=True, timeout=260,
        )
        print(process.stdout, end="")
        if process.stderr:
            print(process.stderr, end="")
        process.check_returncode()
        if args.gui:
            result = (output / "gui-result.txt").read_text()
            print(result)
            if not result.startswith("ASSETOPT_BLENDER_MODAL_PASS"):
                raise RuntimeError(result)
        elif "ASSETOPT_BLENDER_PASS" not in process.stdout or "ASSETOPT_BLENDER_CANCEL_PASS" not in process.stdout:
            raise RuntimeError("Blender tests did not reach the assertions")


if __name__ == "__main__":
    main()
