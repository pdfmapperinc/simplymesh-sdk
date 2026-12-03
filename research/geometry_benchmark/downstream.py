"""Re-evaluate SDK admission following Blender import, weld, normals, and untouched repair."""

import sys
from common import ROOT, BASE, BLENDER, read, save, run, ai_sources, visual_job

if __name__ == "__main__":
    for name, src in ai_sources().items():
        folder = BASE / "repair" / name
        ref = BASE / "ai" / name / "independent" / "source_repaired.glb"
        for label, path in [
            ("B", folder / "B.glb"),
            ("C", folder / "C.glb"),
            ("D", folder / "D.glb"),
            ("E", ref),
        ]:
            d = folder / ("sdk-" + label)
            if not (d / "manifest.json").exists():
                timing = visual_job(path, d, "--levels", "1")
                save(d.with_suffix(".timing.json"), timing)
            print(name, label, read(d / "manifest.json")["status"], flush=True)
        if not (folder / "visual/visual_report.json").exists():
            t = run(
                [
                    sys.executable,
                    ROOT / "tools/visual_qa.py",
                    "--blender",
                    BLENDER,
                    "--source",
                    src,
                    "--out",
                    folder / "visual",
                    "--size",
                    "256",
                    *[
                        z
                        for f in [folder / "B.glb", folder / "C.glb", folder / "D.glb", ref]
                        for z in ["--candidate", f]
                    ],
                ],
                folder / "visual.log",
                timeout=600,
            )
            save(folder / "visual-timing.json", t)
