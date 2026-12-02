#!/usr/bin/env python3
"""Independent, post-freeze source-policy check using held rooms 23500..23511."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import numpy as np
from experiments.final_controller import Model, run_session
from experiments.showdown_rooms import recording
from scripts.finalist_features import sequence_features

SEEDS = range(23500,23512)
KEYS = ("correct", "wrong", "fall_correct", "false_falls", "nonfall", "true_fall", "all", "queries")
METRICS = ("coverage","accepted_accuracy","correct_per_window","wrong_per_window",
           "public_fall_recall","fall_far","queries_per_64")


def ratios(counts):
    c,w,tp,fp,neg,pos,n,q=counts
    return np.array([(c+w)/n,c/(c+w) if c+w else np.nan,c/n,w/n,tp/pos if pos else np.nan,
                     fp/neg if neg else np.nan,64*q/n])


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--model",type=Path,default=ROOT/"results/showdown/model.json")
    ap.add_argument("--output",type=Path,default=ROOT/"results/finalist/source_validation.json")
    args=ap.parse_args()
    content=args.model.read_bytes()
    m=Model.from_dict(json.loads(content))
    runs=[]
    strata={"source_frozen":[],"deployed_cap8":[]}
    for seed in SEEDS:
        data=recording(seed,"cal")
        x=sequence_features(data.h)
        for name,cap in (("source_frozen",0),("deployed_cap8",8)):
            # Independent streams for active queries and retrospective draws.
            seed_active=int(np.random.default_rng([5,seed]).integers(1,2**32))
            seed_audit=int(np.random.default_rng([17,seed]).integers(1,2**32))
            rows,paid,audits=run_session(m,x,data.y,cap=cap,seed=seed_active,
                            audit_seed=seed_audit,align=bool(cap))
            p=np.array([r["public"] for r in rows])
            y=data.y
            counts=np.array([np.sum((p>=0)&(p==y)), np.sum((p>=0)&(p!=y)),
                              np.sum((p==3)&(y==3)),np.sum((p==3)&(y!=3)),
                              np.sum(y!=3),np.sum(y==3),len(y),len(paid)],dtype=int)
            strata[name].append(counts)
            runs.append(dict(room=seed,policy=name,counts=dict(zip(KEYS,counts.tolist())),audit=audits[0],
                             unknown_windows=int(sum(y<0)),public_on_unknown=int(sum((p>=0)&(y<0)))))
    rng=np.random.default_rng(51329)
    draws=rng.integers(0,len(SEEDS),(4096,len(SEEDS)))
    summary={}
    for name,rows in strata.items():
        counts=np.array(rows)
        vals=ratios(counts.sum(0))
        reps=np.array([ratios(c) for c in counts[draws].sum(axis=1)])
        ci=np.nanquantile(reps,[.025,.975],axis=0)
        summary[name]={key:dict(value=float(vals[k]),paired_room_percentile_95=ci[:,k].tolist())
                       for k,key in enumerate(METRICS)}
        summary[name]["counts"]=dict(zip(KEYS,counts.sum(0).tolist()))
    report=dict(model_sha256=hashlib.sha256(content).hexdigest(),
                protocol="fit 22000..22015, choose thresholds 23000..23011; independent validation 23500..23511",
                regime="new synthetic source geometries, cal activity schedule including slow lowering, walking stops and furniture bumps",
                sample="12 room/person/device blocks, 64 non-overlapping eight-second clips per room",
                uncertainty="4096 percentile bootstrap resamples of whole rooms, same indices for both policies; marginal descriptive intervals",
                bounds="Only the random retrospective sample targets completed-block errors; threshold selection has no prospective risk guarantee.",
                summary=summary,rooms=runs)
    args.output.parent.mkdir(exist_ok=True,parents=True)
    args.output.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(summary,indent=2))

if __name__=="__main__":
    main()
