import json
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path


class WorkerJob:
    def __init__(self, output_root):
        self.directory = tempfile.TemporaryDirectory(prefix="assetopt-snapshot-")
        self.scratch = Path(self.directory.name)
        self.input = self.scratch / "source.glb"
        self.marker = self.scratch / "cancel"
        self.output = output_root / f"asset-{uuid.uuid4().hex}"
        self.process = None
        self.reader = None
        self.pending = b""
        self.finished = None
        self.last_seq = 0
        self.cancel_started = None
        self.terminate_started = None

    def start(self, executable, levels=4, packaged=False):
        if os.name != "nt" and packaged:
            local_worker = self.scratch / executable.name
            shutil.copyfile(executable, local_worker)
            local_worker.chmod(0o700)
            executable = local_worker
        events = self.scratch / "events.jsonl"
        with events.open("wb") as stdout, (self.scratch / "worker.log").open("wb") as stderr:
            self.process = subprocess.Popen(
                [
                    str(executable), "optimize", str(self.input), "--out", str(self.output),
                    "--levels", str(levels), "--cancel-file", str(self.marker),
                ],
                stdout=stdout,
                stderr=stderr,
                stdin=subprocess.DEVNULL,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
        self.reader = events.open("rb")

    def cancel(self):
        if self.cancel_started is None:
            self.marker.touch()
            self.cancel_started = time.monotonic()

    def poll(self):
        return_code = self.process.poll()
        if return_code is None and self.cancel_started is not None:
            now = time.monotonic()
            if self.terminate_started is not None and now - self.terminate_started > 2:
                self.process.kill()
            elif self.terminate_started is None and now - self.cancel_started > 2:
                self.process.terminate()
                self.terminate_started = now

        updates = []
        self.pending += self.reader.read(64 * 1024)
        lines = self.pending.split(b"\n")
        self.pending = lines.pop()
        if len(self.pending) > 16 * 1024:
            raise RuntimeError("Worker event exceeds the supported length")
        for line in lines:
            if len(line) > 16 * 1024:
                raise RuntimeError("Worker event exceeds the supported length")
            event = json.loads(line)
            if event.get("schema_version") != "1.0" or event.get("seq") != self.last_seq + 1:
                raise RuntimeError("Unexpected worker event sequence")
            self.last_seq += 1
            if event.get("event") == "finished":
                self.finished = event
            updates.append(event)
        return return_code, updates

    def error(self):
        with (self.scratch / "worker.log").open("rb") as log:
            return log.read(4000).decode("utf-8", errors="replace").strip()

    def close(self):
        if self.process is not None and self.process.poll() is None:
            self.process.kill()
            self.process.wait(timeout=3)
        if self.reader is not None:
            self.reader.close()
        # The worker owns this staging path, derived from this job's UUID.
        staging = self.output.with_name(self.output.name + ".assetopt-staging")
        if staging.is_dir() and not staging.is_symlink():
            shutil.rmtree(staging)
        self.directory.cleanup()
