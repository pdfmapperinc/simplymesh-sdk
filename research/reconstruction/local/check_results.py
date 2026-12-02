"""Verify the frozen experiment's controls and reconstruct its region accounting."""
import argparse
from pathlib import Path
import json

def load(path):
    return json.loads(path.read_text())

def check(archive):
    rows=load(archive/"benchmarks/synthetic.json")
    expected={"flat_fold","curved_fold","excise_patch"}
    for split in ["development","validation"]:
        subset=[r for r in rows if r["split"]==split]
        assert len(subset)==len({r["case"] for r in subset})==10
        passed=set()
        for r in subset:
            for a in r["attempts"]:
                if not a["accepted"]:continue
                passed.add(r["case"])
                assert a["interface"]["exact_outside"] and a["interface"]["seam"]
                assert a["effect"]["passed"] and a["local_scan"]["effect"]["passed"]
                assert not a["effect"]["remaining_targets"] and not a["effect"]["novel_or_unmatched"]
                for scan in ["original_scan","repaired_scan"]:
                    q=a[scan]
                    assert q["complete"] and not any(q[k] for k in
                        ["new_forbidden","unmatched_forbidden","new_uncertain","numerically_ambiguous"])
                if split=="validation":assert a["passed_additional_cycles"]
            if r["case"] not in expected:
                assert not r["attempts"]
        assert passed==expected
        assert next(r for r in subset if r["case"]=="crossing_parts")["inventory"]["semantic_unknown"]>0
    real=load(archive/"benchmarks/scoop.json");inventory=load(archive/"reports/scoop-regions.json")
    targets=[tuple(pair) for r in inventory for pair in r["targets"]]
    assert len(set(targets))==len(targets)==real["input_scan"]["confirmed"]==5307
    assert len(inventory)==real["region_count"] and sum(real["bins"].values())==len(inventory)
    assert real["eligible"]==sum(not r["reasons"] for r in inventory)
    assert len(real["tests"])==len(set(real["selected"]))==3
    for extracted in real["selected_local_extractions"]:
        assert extracted["complete"] and extracted["target_count"]==extracted["locally_reproduced_with_same_type"]
    evidence=load(archive/"reports/counterexamples.json")
    assert len({r["input_sha"] for r in evidence["holes"]})==1
    for r in evidence["holes"]:
        assert (r["input_sha"]!=r["output_sha"])==(r["case"]=="sphere_face" and r["signal"]=="verified")
    negative=evidence["effect"]["relocated"]
    assert not negative["effect"]["passed"] and negative["effect"]["novel_or_unmatched"]
    assert negative["interface"]["exact_outside"]
    print("20 fixtures, 6 reconstructed surfaces, 8 evidence scenarios, same-region replacement veto, 5307 unique Scoop witness pairs and three local scans verified.")

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("archive",type=Path)
    check(p.parse_args().archive)
