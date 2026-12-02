"""Bounded spatial hints for generated faces. Never used by the intersection gate."""
import numpy as np
import trimesh


def spatial_hints(source, candidate, lineage, confidence, limit=24):
    prefix=lineage["exact_source_face_prefix"]
    if prefix:
        if not np.array_equal(source.triangles[:prefix],candidate.triangles[:prefix]):
            raise ValueError("claimed unchanged faces differ")
    faces=np.arange(prefix,len(candidate.faces))
    examples=[]
    group_by_face={face:key for key,ids in confidence["groups"].items() for face in ids}
    if len(faces):
        ids=faces[np.linspace(0,len(faces)-1,min(len(faces),limit),dtype=int)]
        queries=candidate.triangles_center[ids]
        points,dist,near=trimesh.proximity.closest_point(source,queries)
        bary=trimesh.triangles.points_to_barycentric(source.triangles[near],points)
        for i,f in enumerate(ids):
            angle=float(candidate.face_normals[f]@source.face_normals[near[i]])
            group=group_by_face[int(near[i])]
            close=dist[i]<=.003*source.scale and angle>=.95 and group=="apparently_reliable"
            regions=lineage["new_face_regions"]
            examples.append(dict(candidate_face=int(f),exact_source_face=None,repair_region=regions[int(f)-prefix]
                                 if isinstance(regions,list) else regions,nearest_source_triangle=int(near[i]),
                                 barycentric=bary[i].tolist(),distance_over_diagonal=float(dist[i]/source.scale),
                                 normal_cosine=angle,source_class=group,
                                 correspondence="spatial_hint" if close else "unreliable"))
    return dict(exact_unchanged_prefix=prefix,generated_faces=len(faces),
                replaced_source_faces=len(source.faces)-prefix,examples=examples)
