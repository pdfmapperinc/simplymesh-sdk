"""Verify the extracted pair with integer coordinates and rational plane clipping."""
import json
from fractions import Fraction
from pathlib import Path

from intersection_oracle import cross, intersection, plane_section, signed_distances, sub

root = Path(__file__).resolve().parents[1]
record = json.loads((root / "reports/scoop-witness.json").read_text())
face_a, face_b = record["indices"]
points = dict(zip(face_a + face_b, record["quantized_points"]))
vertices = sorted(points)
mapped = [tuple(vertices.index(vertex) for vertex in face) for face in (face_a, face_b)]
assert intersection([points[v] for v in vertices], *mapped) == "intersection_segment"
a, b = [tuple(tuple(map(Fraction, points[v])) for v in face) for face in (face_a, face_b)]
na, nb = [cross(sub(t[1], t[0]), sub(t[2], t[0])) for t in (a, b)]
sa = plane_section(a, signed_distances(b, nb, a))
sb = plane_section(b, signed_distances(a, na, b))
axis = max(range(3), key=lambda i: abs(cross(na, nb)[i]))
lo = max(min(p[axis] for p in segment) for segment in (sa, sb))
hi = min(max(p[axis] for p in segment) for segment in (sa, sb))
assert hi > lo
segment = sorted(p for p in sa | sb if lo <= p[axis] <= hi)
assert segment == sorted(tuple(map(Fraction, p)) for p in record["intersection_segment"])
print("Exact segment extends beyond the single common vertex", record["shared_vertex_ids"])
