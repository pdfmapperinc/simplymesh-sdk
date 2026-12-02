"""Exact rational reference for a pair of nondegenerate triangles (AT04 fixtures)."""
from fractions import Fraction


def sub(a, b):
    return tuple(x-y for x,y in zip(a,b))


def cross(a, b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def dot(a, b):
    return sum(x*y for x,y in zip(a,b))


def interpolate(a,b,t):
    return tuple(x+(y-x)*t for x,y in zip(a,b))


def signed_distances(triangle, normal, points):
    return [dot(normal,sub(p,triangle[0])) for p in points]


def clip(polygon, distances):
    """Clip a convex polygon against a closed half-space."""
    out = []
    for i,b in enumerate(polygon):
        a = polygon[i-1]
        da,db = distances[i-1],distances[i]
        if da*db < 0:
            out.append(interpolate(a,b,da/(da-db)))
        if db >= 0:
            out.append(b)
    return out


def plane_section(tri, distances):
    points = {p for p,d in zip(tri,distances) if d == 0}
    for i,b in enumerate(tri):
        da,db = distances[i-1],distances[i]
        if da*db < 0:
            points.add(interpolate(tri[i-1],b,da/(da-db)))
    return points


def intersection(vertices, face_a, face_b):
    """Classify contacts using authored IDs. Coincident separate sheets are ambiguous."""
    a,b = [tuple(tuple(Fraction(x) for x in vertices[i]) for i in face) for face in (face_a,face_b)]
    na,nb = [cross(sub(t[1],t[0]),sub(t[2],t[0])) for t in (a,b)]
    if not any(na) or not any(nb):
        return "degenerate"
    da,db = signed_distances(b,nb,a),signed_distances(a,na,b)
    if min(da)>0 or max(da)<0 or min(db)>0 or max(db)<0:
        return "disjoint"
    shared = {a[k] for k,i in enumerate(face_a) if i in face_b}
    if not any(da):
        poly = list(a)
        for i,end in enumerate(b):
            begin = b[i-1]
            side = cross(nb,sub(end,begin))
            poly = clip(poly,[dot(side,sub(p,begin)) for p in poly])
        points = set(poly)
        if len(points)>2 and any(any(cross(sub(q,poly[0]),sub(r,poly[0]))) for q in points for r in points):
            return "coplanar_overlap"
    else:
        direction = cross(na,nb)
        axis = max(range(3),key=lambda i:abs(direction[i]))
        p,q = plane_section(a,da),plane_section(b,db)
        if not p or not q:
            return "disjoint"
        lo = max(min(v[axis] for v in p),min(v[axis] for v in q))
        hi = min(max(v[axis] for v in p),max(v[axis] for v in q))
        points = {v for v in p|q if lo <= v[axis] <= hi}
    if not points:
        return "disjoint"
    if points <= shared:
        return "shared_simplex"
    return "point_contact" if len(points)==1 else "intersection_segment"

# The rational oracle above is from benchmarks/intersection_oracle.py at 1b6f107.
# Reconstruct the exported face pairs in their common local coordinate system.
if __name__ == "__main__":
    from pathlib import Path
    import json
    path = Path(__file__).resolve().parents[1] / "reports"
    verified = 0
    for package in ["map-only", "shell", "fish"]:
        report = json.loads((path / (package+".json")).read_text())
        for level in report["lod_candidates"]:
            for key, gate in level.get("intersections", {}).items():
                for sample in gate.get("local_examples", []):
                    a,b = sample["faces"]
                    assert a["world_matrix"] == b["world_matrix"] and a["address"][:3] == b["address"][:3]
                    positions = {}
                    faces = []
                    for f in (a,b):
                        face = []
                        for c in f["corners"]:
                            n = c["vertex"]
                            point = tuple(c["local_position"])
                            assert positions.setdefault(n,point) == point
                            face.append(n)
                        faces.append(face)
                    verdict = intersection(positions,*faces)
                    aliases = {"proper_intersection":"intersection_segment", "boundary_contact":"intersection_segment",
                               "coincident_triangles":"coplanar_overlap"}
                    assert verdict == aliases.get(sample["type"], sample["type"]), (package,key,sample["type"],verdict)
                    verified += 1
    assert verified
    print(verified, "recorded contact witnesses reproduced by exact rational geometry")
