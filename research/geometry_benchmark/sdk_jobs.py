"""Collect unchanged production jobs on accessible clean fixtures and real repairs."""

import sys
from common import BASE, ROOT, ai_sources, digest, native, read, save, visual_job

sys.path.insert(0, str(ROOT / "tests"))
from fixture import grid


def jobs(kind):
    if kind == "clean":
        clean = ROOT / "Test Clean glb models"
        for category in ("Hard Surface", "Organic", "Thin Geometry", "Multi Material", "PBR", "High Poly"):
            (clean / category).mkdir(parents=True, exist_ok=True)
        files = sorted(p for p in clean.rglob("*") if p.is_file() and p.suffix.lower() == ".glb")
        save(
            BASE / "inventory-clean.json",
            {
                "files": [
                    {"path": str(p.relative_to(clean)), "bytes": p.stat().st_size, "sha": digest(p)}
                    for p in files
                ],
                "categories": sorted(p.name for p in clean.iterdir() if p.is_dir()),
            },
        )
        if files:
            raise RuntimeError("Owner inputs appeared: select up to six from the inventory before running.")
        for name, curve, seam in (("plane", 0, False), ("relief", 0.09, True), ("sphere", 0, False)):
            d = BASE / "clean" / name
            d.mkdir(parents=True, exist_ok=True)
            src = d / "original.glb"
            if not src.exists():
                if name == "sphere":
                    import trimesh

                    sys.path.insert(0, str(ROOT / "research/reconstruction"))
                    from mesh_io import write

                    write(src, trimesh.creation.icosphere(subdivisions=4))
                else:
                    grid(src, size=32, curvature=curve, seam=seam)
            for label, opts in [
                *((str(r), ["--levels", "1", "--ratio", str(r / 100)]) for r in (75, 50, 25, 10)),
                *((s, ["--levels", "4", "--lod-strategy", s]) for s in ("independent", "staged")),
            ]:
                dest = d / ("sdk-" + label)
                if not dest.with_suffix(".timing.json").exists():
                    timing = visual_job(src, dest, *opts)
                    save(dest.with_suffix(".timing.json"), timing)
                print(name, label, read(dest / "manifest.json")["status"], flush=True)
    else:
        for name, src in ai_sources().items():
            d = BASE / "ai" / name
            d.mkdir(parents=True, exist_ok=True)
            for mode in ("independent", "staged") if name == "Scoop" else ("independent",):
                dest = d / mode
                if not dest.with_suffix(".timing.json").exists():
                    timing = visual_job(
                        src, dest, "--levels", "2" if name == "Scoop" else "1", "--lod-strategy", mode
                    )
                    save(dest.with_suffix(".timing.json"), timing)
                print(
                    name,
                    mode,
                    [(x["triangles"], x["sha256"]) for x in read(dest / "manifest.json")["lods"]],
                    flush=True,
                )


if __name__ == "__main__":
    jobs(sys.argv[1])
