"""Seal fresh SDK regressions against historical digests, preserving failures."""

from pathlib import Path
import re
from bench import ROOT, WORK, read, save, digest
import sys

sys.path.insert(0, str(ROOT / "tools"))
from asset_corpus import ROOT as ASSETS, sha256


def regress(archive):
    prior = read(ROOT / "progress/v15/reports/regressions.json")
    r = {}
    for n, job in (
        ("Scoop-independent", "ai/Scoop/independent"),
        ("Scoop-staged", "ai/Scoop/staged"),
        ("webp", "regress/webp/result"),
        ("rock-3", "ai/rock-3/independent"),
    ):
        d = WORK / job
        l = read(d / "manifest.json")["lods"]
        assert [x["sha256"] for x in l] == [x["sha256"] for x in prior[n]]
        assert all(digest(d / x["file"]) == x["sha256"] for x in l)
        r[n] = l
    for k, path in (
        ("webp-atlas", "variants/projected512/verified.glb"),
        ("webp-clean", "cleanup/verified.glb"),
        ("repack-original", "repack-source_original/cleanup/verified.glb"),
        ("repack-LOD0", "repack-LOD0/cleanup/verified.glb"),
    ):
        expected = prior[k]
        expected = expected if isinstance(expected, str) else expected["sha"]
        assert digest(WORK / path) == expected
        r[k] = expected
    for k in ("dev", "validation"):
        d = read(WORK / f"pbr-{k}/summary.json")
        r["pbr-" + k] = {n: d[n]["sha"] for n in prior["pbr"][k]}
        for n, sha in r["pbr-" + k].items():
            assert d[n]["published"] and d[n]["lighting"] and sha == prior["pbr"][k][n]["sha"]
    r["swap"] = read(WORK / "pbr-cleanup/result.json")["swapped"]
    assert r["swap"] == prior["swap"]
    sheets = read(WORK / "sheets/results.json")
    r["sheets"] = {k: sheets[k]["states"] for k in prior["sheets"]}
    assert r["sheets"] == prior["sheets"]
    r["weld"] = read(WORK / "weld.json")
    log = (WORK / "regress.log").read_text()
    import json

    r["shell"] = [json.loads(l) for l in log.splitlines() if l.startswith('{"accepted_moves"')]
    assert r["shell"] == prior["shell"] and "negative seed/original checks passed" in log
    r["ctest"] = {
        p.name: re.search(r"100% tests passed out of (\d+)", p.read_text())[1]
        for p in (archive / "logs").glob("ctest*.log")
    }
    r["blender"] = {
        p.stem: [l for l in p.read_text().splitlines() if l.startswith("ASSETOPT_BLENDER_")]
        for p in WORK.glob("blender*.log")
    }
    assert len(r["blender"]) == 4 and all(r["blender"].values()) and list(r["ctest"].values()) == ["6"] * 3
    save(archive / "reports/regressions.json", r)
    rows = read(archive / "reports/corpus-inventory.json")
    ids = [dict(path=r["path"], before=r["sha256"], after=sha256(ASSETS / r["path"])) for r in rows]
    assert len(rows) == 46 and all(r["before"] == r["after"] for r in ids)
    save(archive / "reports/source-identities.json", ids)
    audits = {}
    for n in ("robot", "fixture"):
        d = WORK / "fbx" / n
        z = read(d / "audit.json")
        log = (d / "console.log").read_text()
        z["wall_seconds"] = float(re.search(r"(\S+) real\s+", log)[1])
        z["process_peak_rss_bytes"] = int(re.search(r"(\d+)\s+maximum resident set size", log)[1])
        assert z["before"] == z["after"]
        audits[n] = z
    save(archive / "benchmarks/fbx.json", audits)


if __name__ == "__main__":
    regress(Path(sys.argv[1]))
