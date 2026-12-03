"""Measure a sequential child process tree using process-table snapshots (sampled RSS upper/lower caveats)."""

import subprocess, sys, time, json
from pathlib import Path


def measure(cmd, record):
    start = time.monotonic()
    peak = 0
    samples = 0
    proc = subprocess.Popen(cmd)
    while proc.poll() is None:
        if sys.platform != "win32":
            lines = subprocess.check_output(["ps", "-axo", "pid=,ppid=,rss="], text=True).splitlines()
            rows = [tuple(map(int, l.split())) for l in lines if len(l.split()) == 3]
            tree = {proc.pid}
            while True:
                add = {pid for pid, ppid, rss in rows if ppid in tree} - tree
                if not add:
                    break
                tree.update(add)
            peak = max(peak, sum(rss * 1024 for pid, ppid, rss in rows if pid in tree))
            samples += 1
        time.sleep(0.075)
    record.write_text(
        json.dumps(
            dict(
                code=proc.returncode,
                elapsed=time.monotonic() - start,
                sampled_tree_rss_bytes=peak if samples else None,
                samples=samples,
                interval_s=0.075,
            )
        )
    )
    if proc.returncode:
        raise SystemExit(proc.returncode)


if __name__ == "__main__":
    measure(sys.argv[2:], Path(sys.argv[1]))
