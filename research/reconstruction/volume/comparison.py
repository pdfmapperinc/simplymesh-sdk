"""One matched comparator, v8 smooth patching on the same closed-fold inputs."""
import argparse
from pathlib import Path
import time
from study import load,verify
from volume_field import admissions,save,digest
from run import analyze,ARGS
from experiment import new_candidate


def compare(work):
    answer={}
    for split in ("development","validation"):
        start=time.monotonic()
        base=work/"corpus"/split/"solid_fold"
        src=base/"input.glb"
        s,raw,rows=analyze(src)
        row,=rows
        result=dict(input_sha=digest(src),smooth_reasons=row["reasons"])
        if not row["reasons"]:
            folder=work/"smooth"/split
            new_candidate(src,folder,row,ARGS.probe)
            qa=verify(src,src,work/"runs"/split/"solid_fold/identity.json",folder,row,
                      admissions(s,rows)[0],raw,base/"oracle/truth.glb",load(base/"oracle/labels.json"))
            result.update(accepted=qa["accepted"],gates=qa["reasons"],hash=qa["output_sha"],
                          removed=len(qa["intersection"]["effect"]["eliminated_targets"]),
                          min_angle=qa["shape"]["min_angle"]["min"],visual_iou=qa["visual"]["worst_iou"],
                          geometry=qa["geometry"]["primitives"][0]["quality"],
                          v8_gate=qa["intersection"]["violations"])
        result["total_seconds"]=time.monotonic()-start
        answer[split]=result
    return answer


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("work",type=Path);parser.add_argument("out",type=Path)
    args=parser.parse_args()
    save(args.out,compare(args.work))
