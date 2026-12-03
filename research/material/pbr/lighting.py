"""Second fixed illumination for material QA. Same cameras and gates as the standard suite."""

import json
from pathlib import Path
import subprocess
import sys


def compare(blender, source, candidate, folder):
    folder.mkdir()
    subprocess.run(
        [
            blender,
            "--background",
            "--factory-startup",
            "--python-exit-code",
            "1",
            "--python",
            Path(__file__).resolve(),
            "--",
            folder.resolve(),
            "256",
            source.resolve(),
            "-",
            candidate.resolve(),
        ],
        check=True,
        timeout=180,
        stdout=subprocess.DEVNULL,
    )
    data = json.loads((folder / "visual_report.json").read_text())
    values = list(data["comparisons"].values())
    return dict(
        passed=all(v["passed_sampled_views"] for v in values), rotation_degrees=110, comparisons=values
    )


if __name__ == "__main__":
    import math
    from mathutils import Matrix

    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "blender_headless"))
    import visual_qa

    default_rig = visual_qa.add_lights

    def rotated(scene, center, width):
        default_rig(scene, center, width)
        rotation = Matrix.Rotation(math.radians(110), 3, "Z")
        for light in scene.objects:
            if light.type == "LIGHT":
                light.location = center + rotation @ (light.location - center)
                light.rotation_euler = (center - light.location).to_track_quat("-Z", "Y").to_euler()

    visual_qa.add_lights = rotated
    visual_qa.main()
