"""Assemble small v17 evidence from actual job outputs, without shipping owner geometry."""

import hashlib, json, re, subprocess, sys
from pathlib import Path
from collections import Counter
from run import ROOT, digest, save
from evidence16 import layout
from series import DEV, HOLDOUT, EXTRA, PRO

sys.path.insert(0, str(ROOT / "tools"))
from asset_corpus import ROOT as ASSETS, sha256


def read(path):
    return json.loads(path.read_bytes())


def regress(work, archive):
    old = read(ROOT / "progress/v16/reports/regressions.json")
    result = {}
    for name, folder in (
        ("Scoop-independent", "ai/Scoop/independent"),
        ("Scoop-staged", "ai/Scoop/staged"),
        ("rock-3", "ai/rock-3/independent"),
        ("webp", "regress/webp/result"),
    ):
        d = work / folder
        rows = read(d / "manifest.json")["lods"]
        assert [(r["triangles"], r["sha256"]) for r in rows] == [
            (r["triangles"], r["sha256"]) for r in old[name]
        ]
        assert all(digest(d / r["file"]) == r["sha256"] for r in rows)
        result[name] = rows
    for name, folder in (
        ("webp-atlas", "variants/projected512"),
        ("webp-clean", "cleanup"),
        ("repack-original", "repack-source_original/cleanup"),
        ("repack-LOD0", "repack-LOD0/cleanup"),
    ):
        h = digest(work / folder / "verified.glb")
        assert h == old[name]
        result[name] = h
    for split in ("pbr-dev", "pbr-validation"):
        v = read(work / split / "summary.json")
        s = {
            k: v[k]["sha"] for k in old[split] if v[k]["published"] and v[k]["lighting"]
        }
        assert s == old[split]
        result[split] = s
    for k, v in (
        ("swap", read(work / "pbr-cleanup/result.json")["swapped"]),
        (
            "sheets",
            {
                k: v["states"]
                for k, v in read(work / "sheets/results.json").items()
                if k in old["sheets"]
            },
        ),
        ("weld", read(work / "controls/weld.json")),
    ):
        assert old[k] == v
        result[k] = v
    logs = (work / "regress.log").read_text()
    shell = [
        json.loads(l) for l in logs.splitlines() if l.startswith('{"accepted_moves"')
    ]
    assert shell == old["shell"] and "negative seed/original checks passed" in logs
    result["shell"] = shell
    for k in ("release", "debug", "sanitized"):
        log = (work / f"ctest-{k}.log").read_text()
        assert "100% tests passed" in log and "out of 6" in log
        result["ctest-" + k] = 6
    for k, file in (("4.5.17", "blender45.log"), ("5.2.0", "regress.log")):
        passes = [
            l
            for l in (work / file).read_text().splitlines()
            if l.startswith("ASSETOPT_BLENDER_")
        ]
        assert len(passes) == 3 and all(k in l for l in passes)
        result["blender-" + k] = passes
    for name in ("sphere", "ellipsoid", "curvature"):
        p = work / "placement-regress/cases" / name / "update-50"
        r = read(p / "result.json")
        prior = read(ROOT / "progress/v16/benchmarks/synthetic.json")[name]["update-50"]
        assert r["pass_common"] and r["sha"] == prior["sha"] == digest(
            p / "diagnostic.glb"
        )
        result["update-" + name] = {
            "sha": r["sha"],
            "triangles": r["quality"]["output"]["triangles"],
            "iou": r["iou"],
            "mae": r["mae"],
        }
    save(archive / "reports/regressions.json", result)


def collect(work, archive):
    pro, synthetic, graphs, parts, quality, decisions, resources = (
        {},
        {},
        {},
        {},
        {},
        {},
        {},
    )
    for n in (*DEV, *HOLDOUT, *EXTRA, "metla"):
        folder = work / "full" / n
        modes = ["bounded"] if n == "metla" else ["endpoint", "mixed"]
        if n == "buterfly":
            modes.append("passthrough")
        table = (pro if n in PRO else synthetic).setdefault(n, {})
        if n in PRO and n != "metla":
            table["inspect"] = read(work / "classify" / n / "result.json")
            resources[n + "/inspect"] = read(work / "classify" / (n + "-rss.json"))
        for mode in modes:
            r = read(folder / mode / "native.json")
            graph_file = {"scan": r["scan"], **r["graph"]}
            if n in graphs:
                assert graphs[n]["edges"] == r["graph"]["edges"]
            else:
                graphs[n] = graph_file
            table[mode] = read(folder / mode / "result.json")
            src = (
                ASSETS / "Models" / (n + ".glb")
                if n in PRO
                else work / "full/fixtures" / (n + ".glb")
            )
            for side, glb in (
                ("before", src),
                ("after", folder / mode / "candidate.glb"),
            ):
                if side in table[mode]:
                    accessors = layout(glb)["accessors"]
                    table[mode][side]["render_vertex_entries"] = sum(
                        v["count"] for v in accessors if v["semantic"] == "POSITION"
                    )
            parts.setdefault(n, {})[mode] = r["parts"]
            quality.setdefault(n, {})[mode] = {
                k: v
                for k, v in r.items()
                if k
                in (
                    "global",
                    "assembled_intersection",
                    "status",
                    "exact_assembled_readback",
                )
            }
            resources[n + "/" + mode] = read(folder / (mode + "-rss.json"))
        if (folder / "decision.json").is_file():
            decisions[n] = read(folder / "decision.json")
    # Lossless indexing of labels avoids repeating long stable IDs on every coarse proximity edge.
    for name, graph in graphs.items():
        nodes = [part["id"] for part in next(iter(parts[name].values()))]
        indices = {node: i for i, node in enumerate(nodes)}
        proximity, findings = [], []
        for edge in graph.pop("edges"):
            a, b = indices[edge["a"]], indices[edge["b"]]
            if "box_gap_lower_bound" in edge:
                proximity.append([a, b, edge["box_gap_lower_bound"]])
            if edge["types"]:
                findings.append(
                    dict(
                        a=a,
                        b=b,
                        types=edge["types"],
                        witness_faces=edge["witness_faces"],
                    )
                )
        graph.update(nodes=nodes, proximity=proximity, findings=findings)
    base = {}
    external = {}
    for n in ("cargo", "buterfly", "pet_bed", "mauser"):
        base[n] = {}
        for m in ("sdk", "decimate"):
            d = work / "baseline-timed" / (n + "-" + m)
            z = read(d / "cases" / n / (m + "-50") / "result.json")
            initial = read(work / "baselines/cases" / n / (m + "-50") / "result.json")
            assert (z.get("sha"), z["status"]) == (
                initial.get("sha"),
                initial["status"],
            )
            prior = read(ROOT / "progress/v16/benchmarks/professional.json")[n][
                m + "-50"
            ]
            assert (z.get("sha"), z["status"]) == (prior.get("sha"), prior["status"])
            base[n][m] = {
                k: v
                for k, v in z.items()
                if k
                in (
                    "quality",
                    "reason",
                    "total_seconds",
                    "status",
                    "sha",
                    "source_sha",
                    "scan",
                    "views",
                    "mae",
                    "iou",
                    "violations",
                    "fallback",
                    "bytes",
                )
            }
            resources[n + "/" + m + "-baseline"] = read(
                d.with_name(d.name + "-rss.json")
            )
    for n in ("buterfly", "mauser"):
        external[n] = read(work / (n + "-external") / "result.json")
        resources[n + "/native-Blender-Decimate"] = read(
            work / (n + "-external-resource.json")
        )
    memory = read(work / "memory.json")
    historical_job = ROOT / "out/v16/cases/metla/sdk-50/sdk/report.json"
    if historical_job.exists():
        prev = read(historical_job)["intersections"]["original"]
    else:
        prev = read(ROOT / "progress/v17/reports/intersection-memory.json")[
            "v16_reference"
        ]
    memory["v16_reference"] = {
        k: prev[k]
        for k in (
            "complete",
            "stop_reason",
            "confirmed",
            "semantic_unknown",
            "potential_pairs",
            "pair_tests",
            "index_capacity_bytes",
            "types",
            "numerically_ambiguous",
        )
    }
    save(archive / "reports/intersection-memory.json", memory)
    for name, data in (
        ("reports/graphs", graphs),
        ("reports/classification", parts),
        ("reports/global-qa", quality),
        ("benchmarks/professional", pro),
        ("benchmarks/synthetic", synthetic),
        ("benchmarks/production-and-decimate", base),
        ("benchmarks/external-decimate", external),
        ("benchmarks/resources", resources),
        ("benchmarks/decisions", decisions),
        ("reports/specular-controls", read(work / "controls/specular.json")),
        ("reports/probe-negative", read(work / "full/probe-negative.json")),
    ):
        save(archive / (name + ".json"), data)
    ids = read(archive / "reports/source-before.json")
    current = {
        p.relative_to(ASSETS).as_posix(): sha256(p)
        for p in ASSETS.rglob("*")
        if p.is_file() and p.suffix.lower() in (".fbx", ".glb")
    }
    assert current == ids
    save(archive / "reports/source-after.json", current)
    regress(work, archive)


if __name__ == "__main__":
    collect(*(Path(p) for p in sys.argv[1:]))
