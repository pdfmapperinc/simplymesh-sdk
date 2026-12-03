"""Shared measurements for the v15 offline CPU research bench."""

from pathlib import Path
import hashlib
import json
import os
import re
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
CLI = Path(os.environ.get("ASSETOPT_CLI", ROOT / "build/mac-arm64-cpu-release/assetopt"))
WORKER = CLI.with_name("assetopt_worker")
BLENDER = Path(os.environ.get("ASSETOPT_BLENDER", "/Applications/Blender.app/Contents/MacOS/Blender"))
BASE = Path(os.environ.get("ASSETOPT_STUDY", ROOT / "out/v15")).resolve()
LAB = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_text())


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=1, ensure_ascii=False) + "\n")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(cmd, log, codes=(0,), timeout=360):
    log.parent.mkdir(parents=True, exist_ok=True)
    cmd = list(map(str, cmd))
    timed = ["/usr/bin/time", "-l"] if sys.platform == "darwin" else []
    start = time.monotonic()
    with log.open("w") as stream:
        p = subprocess.run([*timed, *cmd], stdout=stream, stderr=subprocess.STDOUT, timeout=timeout)
    txt = log.read_text(errors="replace")
    if p.returncode not in codes:
        raise RuntimeError(f"{cmd[0]} exit {p.returncode} at {log}: {txt[-1400:]}")
    rss = re.search(r"(\d+)\s+maximum resident set size", txt)
    return dict(
        command=cmd,
        seconds=time.monotonic() - start,
        max_process_rss_bytes=int(rss[1]) if rss else None,
        code=p.returncode,
    )


def native(op, *paths):
    p = subprocess.run([CLI, op, *paths], capture_output=True, text=True, timeout=120)
    if p.returncode not in (0, 4) or not p.stdout.strip():
        raise ValueError(p.stderr.strip() or p.stdout[:500])
    return json.loads(p.stdout)


def visual_job(source, dest, *options):
    return run(
        [
            sys.executable,
            ROOT / "tools/run_visual_job.py",
            "--worker",
            WORKER,
            "--blender",
            BLENDER,
            source,
            "--out",
            dest,
            *options,
        ],
        dest.with_suffix(".log"),
        codes=(0, 2, 4),
        timeout=600,
    )


def ai_sources():
    base = ROOT / "Test AI glb models"
    return {
        name: next((base / folder).glob("*.glb"))
        for name, folder in (
            ("Scoop", "Low level/Scoop"),
            ("rock-3", "Textures models/rock - 3"),
            ("bottle-3", "Textures models/bottle - 3"),
        )
    }
