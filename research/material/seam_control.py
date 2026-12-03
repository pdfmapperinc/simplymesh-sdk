"""Additional closed-shell control for xatlas splitting shared render vertices."""

from pathlib import Path
import sys
from fixtures import fixture
from study import one
from oracle import save


def run(dest):
    dest.mkdir(parents=True, exist_ok=False)
    cube = dest / "cube.glb"
    fixture(cube, "cube", True)
    row = one(cube, cube, dest / "job", "new", 64)
    g = row["geometry"]
    p = row["cast"]["primitives"][0]
    assert p["render_vertices_after"] > p["render_vertices_before"]
    assert g["input"]["boundary_edges"] == g["output"]["boundary_edges"] == 0
    assert g["input"]["topology_vertices"] == g["output"]["topology_vertices"] == 8
    assert g["new_forbidden"] == g["new_uncertain"] == 0 and g["scan_status"] == "passed"
    save(dest / "result.json", row)
    print(
        "render vertices",
        p["render_vertices_before"],
        p["render_vertices_after"],
        "geometry",
        g["input"]["topology_vertices"],
        g["output"]["topology_vertices"],
        "material/visual",
        row["violations"],
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]))
