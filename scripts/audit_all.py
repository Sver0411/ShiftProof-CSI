#!/usr/bin/env python3
"""Verify numerical claims, compiled code, trial-level statistics and reproducibility."""
import argparse
from collections import defaultdict
import csv
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import unquote
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
RESULTS = ROOT / "results"
sys.path.insert(0, str(ROOT))


def ensure(condition, detail):
    if not condition:
        raise ValueError(detail)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path):
    return json.loads(path.read_text())


def read_table(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def run(*args):
    result = subprocess.run([sys.executable, *map(str, args)], cwd=ROOT,
                            capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stdout[-2500:] + result.stderr[-3000:])


def numeric_equal(a, b, tol=1e-9):
    if a == b:
        return True
    try:
        return math.isclose(float(a), float(b), rel_tol=tol, abs_tol=tol)
    except (ValueError, TypeError, OverflowError):
        return False


def compare_rows(rows_a, rows_b, label):
    ensure(len(rows_a) == len(rows_b), f"{label} row count")
    for i, (a,b) in enumerate(zip(rows_a, rows_b)):
        ensure(a.keys() == b.keys(), f"{label} schema")
        for key in a:
            ensure(numeric_equal(a[key], b[key]), f"{label} row {i}, {key}: {a[key]} vs {b[key]}")


def verify_cohort(directory, first):
    from experiments.simulator import REGIMES
    from experiments.statistics import METHODS, OUTCOMES
    from scripts.rf_reference import FEATURE_NAMES
    cfg = read_json(directory/"experiment_config.json")
    ensure((cfg["first_seed"], cfg["seeds"]) == (first,24), "cohort bounds")
    ensure(cfg["methods"] == list(METHODS) and len(METHODS) == 7, "comparator identities")
    ensure(cfg["regimes"] == list(REGIMES) and len(REGIMES) == 9, "regime identities")
    ensure(cfg["feature_names"] == list(FEATURE_NAMES) and len(FEATURE_NAMES)==20, "feature names")
    ensure((cfg["tone_count"],cfg["window_packets"],cfg["packet_hz"])==(52,32,4), "PHY dimensions")
    ensure(cfg["streams"]==dict(fit=11,calibration=12,pilot=21,audit=31,score=41), "split independence")
    ensure(cfg["bootstrap_resamples"]>=4096 and cfg["sign_flip_resamples"]>=32768, "inference settings")
    for src,digest in cfg["files_sha256"].items():
        ensure(sha(ROOT/src)==digest,f"stale run, {src} changed")
    seeds=range(first,first+24)
    groups={(s,r,m) for s in seeds for r in REGIMES for m in METHODS}
    sessions={}
    for sess in read_table(directory/"experiment_sessions.csv"):
        key=(int(sess["seed"]),sess["regime"])
        ensure(key not in sessions, "duplicate session")
        sessions[key]=sess
        scores=json.loads(sess["pilot_scores"])
        labels=json.loads(sess["audit_labels"])
        trigger=sum(p>float(sess["shift_q_source"]) for p in scores)
        ensure(len(scores)==5 and trigger==int(sess["pilot_shift"]), "pilot trigger")
        ensure(len(labels)==int(sess["requests"])==(24 if trigger>=3 else 0), "label cap")
        ensure(sum(y<0 for y in labels)==int(sess["unknown_verified"]), "unknown label accounting")
    ensure(set(sessions)=={(s,r) for s in seeds for r in REGIMES}, "session inventory")
    trials=defaultdict(list)
    for row in read_table(directory/"trials.csv.gz"):
        key=(int(row["seed"]), row["regime"], row["method"])
        ensure(key in groups, f"unexpected trial {key}")
        trials[key].append(row)
    ensure(set(trials)==groups, "missing trial group")
    metrics=read_table(directory/"experiment_metrics.csv")
    ensure(len(metrics)==len(groups)==len({(int(i["seed"]),i["regime"],i["method"]) for i in metrics}),
           "metric row inventory")
    total_windows = 0
    for record in metrics:
        s,r,m=int(record["seed"]),record["regime"],record["method"]
        trial=trials[s,r,m]
        target=trials[s,r,"tt_bcc"]
        n=len(trial)
        ensure(n==int(record["n"])==(48 if r=="multi_person" else 64), "test counts")
        if m=="tt_bcc":
            total_windows+=n
        y=[int(i["true"]) for i in trial]
        ensure([i["true"] for i in target]==[i["true"] for i in trial], "paired labels")
        ensure([int(i["window"]) for i in trial]==list(range(n)), "trial indices")
        raw=[int(i["raw"]) for i in trial]
        pred=[int(i["decision"]) for i in trial]
        ensure(all(0<=v<4 for v in raw), "invalid raw decision")
        known=sum(v>=0 for v in y)
        emitted=sum(v>=0 for v in pred)
        check={"coverage":emitted/n, "n_accepted":emitted}
        if known:
            check["accuracy"]=sum(v==u for u,v in zip(y,raw))/known
        for name,decision in (("",raw),("public_",pred)):
            present=set(y)-{-1}
            if present:
                def f1(k):
                    tp=sum(v==k and u==k for u,v in zip(y,decision))
                    return 2*tp/(y.count(k)+decision.count(k))
                check[name+"macro_f1"]=sum(map(f1,present))/len(present)
            if 3 in y:
                check[name+"fall_recall"]=sum(v==3 and u==3 for u,v in zip(y,decision))/y.count(3)
            check[name+"false_alarm_rate"]=sum(v==3 and u!=3 for u,v in zip(y,decision))/(n-y.count(3))
        correct=sum(v==u and u>=0 for u,v in zip(y,pred))
        accepted_known=sum(v>=0 and u>=0 for u,v in zip(y,pred))
        check["accepted_accuracy"]=correct/accepted_known if accepted_known else ""
        check["wrong_and_accepted"]=(accepted_known-correct)/known if known else ""
        for key,value in check.items():
            ensure(numeric_equal(record[key],value),f"trial count mismatch {s,r,m,key}")
        if m=="tt_bcc":
            sess=sessions[s,r]
            for i,v in zip(trial,pred):
                mask=int(i["set_mask"])
                ensure(0<=mask<16 and i["queries"]==sess["requests"], "gate log")
                if int(sess["unknown_verified"]) or float(i["shift_score"])>float(sess["shift_q_epoch"]):
                    expected=-2
                elif mask and mask & (mask-1)==0:
                    expected=mask.bit_length()-1
                else:
                    expected=-1
                ensure(v==expected, "public gate mismatch")
        else:
            ensure(pred==raw and all(int(i["queries"])==0 for i in trial), "baseline decisions/charges")
    summary=read_table(directory/"experiment_summary.csv")
    ensure(len(summary)==len(REGIMES)*len(METHODS)*len(OUTCOMES), "summary inventory")
    comparisons=read_table(directory/"experiment_comparisons.csv")
    families=defaultdict(list)
    for row in comparisons:
        families[row["regime"],row["metric"]].append(row)
    ensure(len(families)==len(REGIMES)*len(OUTCOMES), "paired endpoint inventory")
    for family in families.values():
        ensure({i["baseline"] for i in family}==set(METHODS)-{"tt_bcc"}, "paired method inventory")
        valid=sorted((i for i in family if i["p"]),key=lambda row:float(row["p"]))
        prev=0
        for j,i in enumerate(valid):
            p=float(i["p"])
            ensure(0<p<=1, "invalid paired test")
            prev=max(prev,min(1,(len(valid)-j)*p))
            ensure(numeric_equal(prev,i["p_holm"]), "incorrect Holm adjustment")
    return dict(seeds=len(seeds),regimes=len(REGIMES),methods=len(METHODS),windows=total_windows,
                predictions=total_windows*len(METHODS),audited_sessions=sum(int(i["requests"])>0 for i in sessions.values()))


def replay(directory, temp, first, full):
    n=24 if full else 1
    run("scripts/run_experiments.py","--first-seed",first,"--seeds",n,"--output-dir",temp)
    for f in ("trials.csv.gz","experiment_sessions.csv","experiment_metrics.csv","experiment_coverage.csv"):
        original=read_table(directory/f)
        if not full:
            original=[r for r in original if int(r["seed"])==first]
        compare_rows(original,read_table(temp/f),f)
    if full:
        for f in ("experiment_summary.csv","experiment_comparisons.csv"):
            compare_rows(read_table(directory/f),read_table(temp/f),f)
    return f"{n} complete worlds matched"


def environment():
    try:
        import numpy
        import scipy
    except ImportError:
        # macOS may have a second system Python with the prepared scientific packages.
        candidate="/usr/bin/python3"
        if (Path(candidate).exists() and os.path.realpath(candidate)!=os.path.realpath(sys.executable)
                and subprocess.run([candidate,"-c","import numpy, scipy"],capture_output=True).returncode==0):
            os.execv(candidate,[candidate,*sys.argv])
        raise SystemExit("Install NumPy and SciPy in this interpreter using requirements.txt")


def sources_and_vectors():
    from scripts.public_results import EXTENDED, PUBLIC_TABLES

    excluded = re.compile(
        r"osaka|nagoya|utokyo|tokyo|keio|naist|japanese|graduate|admissions?|professor|"
        r"tournament|showdown|red[- ]?team|finalist|champion|track[ _-]+[abcd]\b|"
        r"pc chair|4-to-2|2-to-1|p2_cand_|track2_|/Users/mac/", re.IGNORECASE)
    documents = [ROOT/"README.md", *(ROOT/"docs").glob("*.md"), ROOT/"native/README.md",
                 ROOT/"experiments/incumbents/README.md"]
    for f in documents:
        text=f.read_text()
        ensure(not excluded.search(text),f"private terminology in {f.relative_to(ROOT)}")
        for t in re.findall(r'\]\(([^()\s]+)\)',text):
            if "://" in t:
                continue
            path, _, anchor=unquote(t).partition("#")
            target=f.parent/path if path else f
            ensure(not Path(path).is_absolute() and target.exists(),f"broken relative link {t} in {f}")
            if anchor and target.suffix==".md":
                headings=re.findall(r"^#{1,6} +(.+)$",target.read_text(),re.MULTILINE)
                slugs={re.sub(r"[^\w -]","",heading.lower()).replace(" ","-") for heading in headings}
                ensure(anchor in slugs,f"missing heading for {t} in {f}")
    for table in (*PUBLIC_TABLES.glob("*.csv"), EXTENDED/"study_summary.json", EXTENDED/"joint_summary.json"):
        ensure(not excluded.search(table.read_text()),f"private terminology in {table.relative_to(ROOT)}")
    for f in ("README.md","docs/THEORY_AND_PROOFS.md","docs/PAPER_BLUEPRINT.md","docs/RESULTS.md","native/firmware.h"):
        ensure((ROOT/f).stat().st_size>100,f)
    for f,inputs in {"rf_invariance.svg":[ROOT/"scripts/make_figures.py",ROOT/"scripts/rf_reference.py"],
                      "benchmark.svg":[RESULTS/"experiment_summary.csv",RESULTS/"experiment_config.json",ROOT/"scripts/make_figures.py"],
                      "selective.svg":[RESULTS/"experiment_coverage.csv",RESULTS/"experiment_config.json",ROOT/"scripts/make_figures.py"],
                     "temporal_visibility.svg":[ROOT/"scripts/plot_feature_physics.py",RESULTS/"receiver_validation/feature_checks.json",
                                             ROOT/"experiments/simulator.py",ROOT/"scripts/finalist_features.py"],
                     "sealed_frontier.svg":[ROOT/"scripts/plot_showdown.py",RESULTS/"sealed_multi_room/tables/frontier.csv",
                                            RESULTS/"sealed_multi_room/tables/summary.csv",RESULTS/"sealed_multi_room/seal.json"],
                     "sealed_stress.svg":[ROOT/"scripts/plot_showdown.py",RESULTS/"sealed_multi_room/tables/summary.csv",
                                          RESULTS/"sealed_multi_room/seal.json",RESULTS/"sealed_multi_room/sealed.jsonl.gz"]}.items():
        xml=ET.parse(ROOT/"assets"/f).getroot()
        tags=[e.tag.split("}")[-1] for e in xml.iter()]
        ensure("image" not in tags and "text" in tags and tags.count("path")>7, f"non-vector or empty {f}")
        meta=ET.tostring(xml,encoding="unicode")
        ensure(all(sha(i) in meta for i in inputs),f"stale figure {f}")
        ensure(not excluded.search(meta),f"private terminology in {f}")
    return "publication terminology, Markdown links, SVG vectors and figure data hashes verified"


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--full-replay",action="store_true",help="resimulate both complete cohorts and the closure ablation")
    ap.add_argument("--full-sealed-replay",action="store_true",help="independently regenerate all 24 sealed multi-room evaluation rooms")
    ap.add_argument("--full-showdown-replay",action="store_true",dest="full_sealed_replay",help=argparse.SUPPRESS)
    ap.add_argument("--idf-build",type=Path,help="also rebuild ESP32-S3 objects against this configured IDF build")
    ap.add_argument("--linked-idf-build",type=Path,help="also recompile the linked C11 objects and recheck this IDF build")
    ap.add_argument("--full-extended-replay",action="store_true",help="regenerate all extended care-event study rooms")
    ap.add_argument("--full-champion-replay",action="store_true",dest="full_extended_replay",help=argparse.SUPPRESS)
    ap.add_argument("--canonical",type=Path,help="also replay the comparator archive comparison with this checkout")
    ap.add_argument("--report",type=Path,help="write a JSON record of this invocation")
    args=ap.parse_args()
    environment()
    from scripts import audit_champion, audit_showdown

    checks={}
    def stage(name, fn):
        checks[name]=fn()
        print(f"PASS  {name}",flush=True)
    with tempfile.TemporaryDirectory(prefix="shiftproof-audit-") as tmp:
        tmp=Path(tmp)
        def theorems():
            target=tmp/"theorems.json"
            run("scripts/verify_theorems.py","--output",target)
            t=read_json(target)
            ensure(t["all_checks_passed"], "theorem verifier")
            ensure(t["invariance"]["feature_max_abs_error"]<1e-12,"RF error")
            # Floating point can differ in the last few digits across BLAS builds.
            def equivalent(a,b):
                if isinstance(a,dict):
                    return isinstance(b,dict) and a.keys()==b.keys() and all(equivalent(a[k],b[k]) for k in a)
                if isinstance(a,list):
                    return isinstance(b,list) and len(a)==len(b) and all(equivalent(i,j) for i,j in zip(a,b))
                return numeric_equal(a,b,tol=1e-8)
            ensure(equivalent(t,read_json(RESULTS/"theorems.json")),"published theorem witnesses stale")
            return t["invariance"]["feature_max_abs_error"]
        def native():
            run("scripts/measure_native.py","--out",tmp/"native")
            for directory in (tmp/"native",RESULTS):
                n=read_json(directory/"native_benchmark.json")
                p=read_json(directory/"native_parity.json")
                ensure(0<n["working_bytes_including_model_serial_buffer_and_runtime_stack_bound"]<12*1024,"native memory")
                ensure(n["runtime_heap_delta_bytes"]==0 and not n["imported_allocator_symbols"], "heap probe")
                ensure(p["windows"]==p["equal_public_decisions"]==p["equal_prediction_set_masks"], "gate parity")
                ensure(p["features_per_window"]==20 and p["max_abs_feature_error"]<1e-12,"DSP parity")
                ensure(n["text_bytes"]>0 and n["timing"]["serial"]["median_us_per_window"]>0,"native measurements")
            return dict(model_bytes=n["model_bytes"],parity_windows=p["windows"])
        stage("theorem identities, obstructions and bounds",theorems)
        stage("strict native build, parser, resource measurement and parity",native)
        def target_check():
            published=read_json(RESULTS/"esp32s3_objects.json")
            ensure(published["idf_callback_compiled"] and published["target"]=="ESP32-S3", "target callback")
            ensure(0<published["working_bytes_including_runtime_object_stack_sum"]<12288 and
                   not published["external_allocator_imports"] and published["core_object_text_bytes"]>0,
                   "target resources")
            if args.idf_build:
                run("scripts/cross_compile_esp32s3.py","--idf-build",args.idf_build.resolve(),
                    "--out",tmp/"target.json")
                ensure(read_json(tmp/"target.json")==published,"target rebuild differs from recorded SDK/compiler")
            return dict(recompiled=bool(args.idf_build),working_bytes=published["working_bytes_including_runtime_object_stack_sum"])
        stage("ESP32-S3 resource accounting",target_check)
        def common():
            pub=read_json(RESULTS/"common_baseline_parity.json")
            ensure(pub["local_trial_archive_sha256"]==sha(RESULTS/"trials.csv.gz"),"stale peer comparison")
            ensure(pub["local_simulator_sha256"]==sha(ROOT/"experiments/simulator.py"),"peer simulation")
            methods=pub["methods"].values()
            ensure(sum(r["rows"] for r in methods)==47616 and
                   all(value==0 for r in methods for key,value in r.items() if key!="rows"),"peer parity")
            if args.canonical:
                run("scripts/check_common_baselines.py",args.canonical.resolve(),"--output",tmp/"common.json")
                ensure(read_json(tmp/"common.json")==pub,"peer evidence differs")
            return dict(recompared=bool(args.canonical),common_decisions=47616)
        stage("shared benchmark comparability",common)
        for name,first,directory in (("primary",4100,RESULTS),("confirmation",4124,RESULTS/"confirmation")):
            stage(name+" trial-level audit",lambda:verify_cohort(directory,first))
            stage(name+" independent replay",lambda:replay(directory,tmp/name,first,args.full_replay))
        if args.full_replay:
            def ablation():
                run("scripts/run_experiments.py","--closure-only","--output-dir",tmp/"closure")
                compare_rows(read_table(RESULTS/"ablation_closure_only.csv"),
                             read_table(tmp/"closure/experiment_summary.csv"),"ablation")
                return "24 closure-only worlds matched"
            stage("closure-only ablation replay",ablation)
        stage("sealed multi-room ledgers, comparator frontier and statistics",lambda:audit_showdown.ledgers(tmp))
        def showdown_replay():
            options=["--full"] if args.full_sealed_replay else []
            run("scripts/run_showdown.py","replay",*options)
            return "24 sealed rooms matched" if options else "first sealed room matched across all 18 arms"
        stage("independent multi-room packet and policy replay",showdown_replay)
        stage("receiver feature, controller and signed-tone fixtures",lambda:audit_showdown.fixtures(tmp))
        stage("linked ESP32-S3 image, map and static resource evidence",
              lambda:audit_showdown.image_check(tmp,args.linked_idf_build.resolve() if args.linked_idf_build else None))
        stage("sealed byte-to-decision C11/Python replay",lambda:audit_showdown.live_replay(tmp))
        stage("extended study seal, continuous event clocks and matched frontiers",audit_champion.fresh)
        stage("compact receiver arithmetic, receipts and visibility",lambda:audit_champion.edge_cases(tmp))
        stage("compact ESP32-S3 linked release and repeat artifacts",audit_champion.target)
        stage("entire inherited seal through canonical C11 arithmetic",lambda:audit_champion.historical(tmp))
        if args.full_extended_replay:
            def fresh_replay():
                run("scripts/run_champion.py","replay")
                return "24 fresh rooms across eight arms reproduced byte for byte"
            stage("fresh simulation byte replay",fresh_replay)
        stage("reports and figures",sources_and_vectors)
    report=dict(status="pass",passed=len(checks),failed=0,full_replay=args.full_replay,
                full_sealed_replay=args.full_sealed_replay,full_extended_replay=args.full_extended_replay,checks=checks)
    if args.report:
        args.report.write_text(json.dumps(report,indent=2)+"\n")
    print(f"{len(checks)}/{len(checks)} checks passed (100%)")


if __name__=="__main__":
    main()
