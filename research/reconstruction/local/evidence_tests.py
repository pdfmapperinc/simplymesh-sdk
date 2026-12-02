"""Counterexamples for semantic evidence, exact lineage and positive repair effect."""
from pathlib import Path

import numpy as np
from experiment import command, digest, exact_outside, gain_gate, inspect_candidate, parser, read_json
from mesh_io import mesh, read, save, write
from reconstruct import generate
from evaluate import evaluate


def resolve_receipts(source, subject, claims, trusted):
    if not claims:return "abstain_missing"
    values=set()
    for claim in claims:
        issuer,asset,sha,value=claim
        if claim not in trusted or asset!=subject or sha!=digest(source) or value not in ("closed","open"):
            return "abstain_unverifiable"
        values.add(value)
    if len(values)!=1:return "abstain_conflict"
    return "propose_closure" if values=={"closed"} else "preserve_aperture"


def holes(args,folder):
    corpus=Path("out/v7/corpus/validation")
    assert digest(corpus/"sphere_face/input.glb")==digest(corpus/"sphere_aperture/input.glb")
    rows=[]
    for case,intent in [("sphere_face","closed"),("sphere_aperture","open")]:
        d=corpus/case;src=d/"input.glb";sha=digest(src)
        claim=("synthetic_author",case,sha,intent)
        opposing=("synthetic_second_author",case,sha,"open" if intent=="closed" else "closed")
        trusted=frozenset([claim,opposing])
        for name,signals in [("none",[]),("verified",[claim]),("contradictory",[claim,opposing]),
                             ("unverified",[("unknown",case,sha,intent)])]:
            choice=resolve_receipts(src,case,signals,trusted)
            out=src
            if choice=="propose_closure":
                dest=folder/(case+"-"+name)
                generate(src,dest,"patch",args.probe.resolve())
                out=dest/"candidate.glb"
            labels=read_json(d/"oracle/labels.json")
            qa=evaluate(src,d/"oracle/truth.glb",labels,out,args.cli)
            rows.append(dict(case=case,signal=name,decision=choice,input_sha=sha,output_sha=digest(out),
                             truth_verdict=qa["verdict"],violations=qa["violations"],
                             evidence_is_synthetic=True))
            if name=="verified":assert qa["verdict"]=="passed"
            else:assert out==src and choice.startswith("abstain_")
        assert resolve_receipts(src,"different_asset",[claim],trusted)=="abstain_unverifiable"
    return rows


def displaced_defect(args,folder):
    source=args.work/"corpus/development/flat_fold/input.glb"
    truth=read(source.parent/"oracle/truth.glb")
    m=read(source); row=read_json(args.work/"runs/development/flat_fold/regions.json")[0]
    original_moved=np.flatnonzero(np.any(m.vertices!=truth.vertices,axis=1)).item()
    delta=m.vertices[original_moved]-truth.vertices[original_moved]
    ids=row["faces"];keep=sorted(set(range(len(m.faces)))-set(ids))
    # Relocate the bad star to a different interior vertex of the same frozen disk.
    neighbor=original_moved+1
    touched=np.flatnonzero(np.any(truth.faces==neighbor,axis=1))
    assert set(touched)<=set(ids)
    vs=truth.vertices.copy();vs[neighbor]+=delta
    dest=folder/"relocated";dest.mkdir(parents=True,exist_ok=True)
    bad=mesh(vs,truth.faces[keep+ids])
    write(dest/"candidate.glb",bad,source)
    origins=dict(faces=keep+[None]*len(ids),removed=ids,region=row["id"],boundary=row["boundary"],
                 new_region_faces=list(range(len(keep),len(m.faces))),transition_moved=[])
    save(dest/"origins.json",origins)
    pairs=command(args.scan,source)["pairs"]
    audit=inspect_candidate(source,dest,row,pairs,args,source,args.work/"runs/development/flat_fold/identity.json")
    assert audit["interface"]["exact_outside"] and audit["interface"]["seam"]
    assert audit["effect"]["eliminated_targets"] and audit["effect"]["novel_or_unmatched"]
    assert "positive_repair_effect" in audit["violations"] and "native_lineage" in audit["violations"]
    unchanged=gain_gate(pairs,pairs,list(range(len(m.faces))),row["targets"])
    assert not unchanged["passed"]
    changed=read(dest/"candidate.glb")
    positions=changed.vertices.copy();positions[changed.faces[0,0],2]+=.01
    assert not exact_outside(m,mesh(positions,changed.faces),origins,row)
    fake=origins.copy();fake["faces"]=keep+ids
    save(dest/"forged.json",fake)
    import subprocess
    forged=subprocess.run([args.scan,source,source,args.work/"runs/development/flat_fold/identity.json",
                           dest/"candidate.glb",dest/"forged.json"],capture_output=True,text=True)
    assert forged.returncode!=0 and "changed" in forged.stderr
    return dict(relocated=audit,unchanged_gain=unchanged,forged_origin=forged.stderr.strip(),
                outside_change_detected=True,source_vertex=int(original_moved),relocated_vertex=int(neighbor))


if __name__=="__main__":
    p=parser();p.add_argument("result",type=Path)
    args=p.parse_args()
    folder=args.work/"counterexamples";folder.mkdir(parents=True,exist_ok=True)
    save(args.result,dict(holes=holes(args,folder),effect=displaced_defect(args,folder)))
