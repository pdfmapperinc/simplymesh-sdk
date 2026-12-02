"""Build a local Blender extension ZIP with the native CPU worker."""
import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--blender", required=True, type=Path)
    parser.add_argument("--worker", required=True, type=Path)
    parser.add_argument("--platform", required=True, choices=("macos-arm64", "windows-x64"))
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()

    source = Path(__file__).resolve().parents[1]
    target = args.out.resolve()
    target.mkdir(parents=True, exist_ok=True)
    binary_name = "assetopt_worker.exe" if args.platform == "windows-x64" else "assetopt_worker"
    if args.worker.name != binary_name or not args.worker.is_file():
        parser.error(f"Expected an existing {binary_name}")
    packages = args.worker.resolve().parent / "vcpkg_installed"
    triplet = {"macos-arm64": "arm64-osx", "windows-x64": "x64-windows-static"}[args.platform]
    with tempfile.TemporaryDirectory(prefix="assetopt-ext-") as directory:
        staged = Path(directory) / "assetopt"
        shutil.copytree(source / "blender_addon", staged, ignore=shutil.ignore_patterns("__pycache__", "binaries"))
        shutil.copy2(source / "blender_headless" / "visual_qa.py", staged / "visual_qa.py")
        manifest = staged / "blender_manifest.toml"
        text = manifest.read_text(encoding="utf-8")
        manifest.write_text(text.replace("[permissions]", f'platforms = ["{args.platform}"]\n\n[permissions]'), encoding="utf-8")
        (staged / "binaries").mkdir()
        shutil.copy2(args.worker, staged / "binaries" / binary_name)
        (staged / "licenses").mkdir()
        for name in ("meshoptimizer", "cgltf", "nlohmann-json"):
            shutil.copyfile(packages / triplet / "share" / name / "copyright", staged / "licenses" / f"{name}.txt")
        subprocess.run(
            [args.blender.resolve(), "--background", "--factory-startup", "--command", "extension", "build",
             "--source-dir", staged, "--output-dir", target, "--split-platforms"],
            check=True,
        )


if __name__ == "__main__":
    main()
