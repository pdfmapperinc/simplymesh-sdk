"""Bounded research selection. Selection views rank candidates before final re-render."""

import sys
from bench import WORK, ROOT, BLENDER, read, save, source, digest, call


def allowed(view):
    return view["iou"] is None or (
        view["iou"] >= 0.995
        and view["masked_rgb_mae_linear"] is not None
        and view["masked_rgb_mae_linear"] <= 0.04
        and view["new_enclosed_background_pixels"] <= max(4, view["reference_pixels"] * 0.0005)
    )


def select(name):
    folder = WORK / "cases" / name
    update = read(folder / "update-50/result.json")
    alt = "sdk-10" if update["status"] == "unavailable" else "update-75"
    order = ["sdk-50", "update-50", alt]
    candidates = []
    ranked = []
    for key in order:
        result = read(folder / key / "result.json")
        if not result.get("quality"):
            candidates.append(dict(key=key, reason=result.get("reason")))
            continue
        views = [x for x in result["views"] if not x["holdout"] and x["iou"] is not None]
        accepted = not result["violations"] and views and all(allowed(x) for x in views)
        data = result["quality"]["output"]
        candidates.append(
            dict(
                key=key,
                sha=result["sha"],
                selection=bool(accepted),
                triangles=data["triangles"],
                bytes=result["bytes"],
                render_vertices=data["render_vertices"],
            )
        )
        if accepted:
            score = (
                bool(result.get("fallback")),
                result["bytes"],
                data["render_vertices"],
                max(v["masked_rgb_mae_linear"] for v in views),
                data["triangles"],
                key,
            )
            ranked.append((score, key, result))
    dest = WORK / "select" / name
    dest.mkdir(parents=True, exist_ok=True)
    outcome = dict(shortlist=candidates, order=[k for _, k, _ in sorted(ranked)], final=[], selected=None)
    save(dest / "before-final.json", outcome)
    for _, key, row in sorted(ranked):
        cand = folder / key / ("sdk/LOD0.glb" if key.startswith("sdk") else "diagnostic.glb")
        assert digest(cand) == row["sha"]
        d = dest / key
        info = call(
            [
                sys.executable,
                ROOT / "tools/visual_qa.py",
                "--blender",
                BLENDER,
                "--source",
                source(name),
                "--candidate",
                cand,
                "--out",
                d,
                "--size",
                256,
            ],
            dest / (key + ".log"),
            timeout=600,
        )
        v = next(iter(read(d / "visual_report.json")["comparisons"].values()))
        final = [r for r in v["views"] if r["holdout"]]
        ok = len(final) == 2 and any(r["iou"] is not None for r in final) and all(allowed(r) for r in final)
        assert digest(cand) == row["sha"] and digest(source(name)) == row["source_sha"]
        outcome["final"].append(dict(key=key, sha=row["sha"], passed=ok, holdout=final, timing=info))
        if ok:
            outcome.update(selected=key, fallback=bool(row.get("fallback")))
            break
    save(dest / "result.json", outcome)


if __name__ == "__main__":
    for name in sys.argv[1:]:
        select(name)
