#!/usr/bin/env python3
"""Run all seven methods on identical independent worlds and export auditable predictions."""
import argparse
import csv
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import sys
import time

# Set before NumPy loads its backend; only tiny dense matrices are used.
for thread_var in ("OPENBLAS_NUM_THREADS", "VECLIB_MAXIMUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
    os.environ[thread_var] = "1"

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from experiments.baselines import Baseline, SelfTrainer
from experiments.controller import ALPHA, SHIFT_ALPHA, FrozenModel
from experiments.simulator import CLASSES, REGIMES, labels_for, simulate
from experiments.statistics import METHODS, aggregate, aggregate_resources, coverage_curve, metrics, write_csv
from scripts.rf_reference import FEATURE_NAMES, features, packet_channels, temporal_features

TRAIN_PER_CLASS, CAL_COUNT, TEST_PER_CLASS = 32, 80, 16
PILOT_COUNT, TRIGGER_COUNT, BUDGET = 5, 3, 24
TRIAL_FIELDS = ("seed", "regime", "window", "true", "method", "raw", "decision",
                "confidence", "shift_score", "drift", "queries", "set_mask", "live_q")


def data(seed, stream, regime, per_class=None, count=None):
    labels = labels_for(seed, stream, regime, per_class=per_class, count=count)
    return simulate(seed, regime, labels, stream), labels


def closure_only(h):
    return temporal_features(packet_channels(h)[..., :4])


def fit(seed, transform=features):
    train, labels = data(seed, 11, "source", per_class=TRAIN_PER_CLASS)
    cal, verified = data(seed, 12, "source", count=CAL_COUNT)
    x = transform(train)
    model = FrozenModel(x, labels)
    thresholds = model.calibrate(transform(cal), verified)
    baselines = {method: Baseline(method, train, labels, seed) for method in METHODS[1:5]}
    return train, labels, x, model, thresholds, baselines


def session_gate(seed, regime, model, source_q, pilot_x, transform=features):
    """Caller supplies pilot CSI only. The controller requests a fresh full block on trigger."""
    pilot_shift = model.score(pilot_x)[2]
    alarms = int(np.count_nonzero(pilot_shift > source_q[1]))
    thresholds = source_q
    audit_x = np.empty((0, pilot_x.shape[1]))
    responses = np.empty(0, dtype=int)
    if alarms >= TRIGGER_COUNT:
        audit, responses = data(seed, 31, regime, count=BUDGET)
        audit_x = transform(audit)
        if np.all(responses >= 0):
            thresholds = model.calibrate(audit_x, responses)
    unknown = int(np.count_nonzero(responses < 0))
    record = dict(seed=seed, regime=regime, pilot_n=len(pilot_x), pilot_shift=alarms,
                  requests=len(responses), budget=BUDGET, unknown_verified=unknown,
                  q_source=source_q[0], q_epoch=thresholds[0],
                  shift_q_source=source_q[1], shift_q_epoch=thresholds[1],
                  pilot_scores=json.dumps(pilot_shift.tolist(), separators=(",", ":")),
                  audit_labels=json.dumps(responses.tolist(), separators=(",", ":")))
    return record, thresholds, audit_x


def evaluate_regime(seed, regime, fitted, writer, all_metrics, curves, sessions, transform=features):
    _, train_y, train_x, model, source_q, baselines = fitted
    pilot, _ = data(seed, 21, regime, count=PILOT_COUNT)
    pilot_x = transform(pilot)
    session, thresholds, audit_x = session_gate(seed, regime, model, source_q, pilot_x, transform)
    sessions.append(session)
    test, truth = data(seed, 41, regime, per_class=TEST_PER_CLASS)
    x = transform(test)
    raw, gap, decision, shift, mask = model.predict(x, *thresholds, lock=session["unknown_verified"] > 0)
    selftrain = SelfTrainer(train_x, train_y)
    selftrain.predict(np.concatenate((pilot_x, audit_x)))
    pseudo, self_gap, displacement = selftrain.predict(x)
    for method in METHODS:
        drift = np.zeros(len(truth))
        shift_stat = np.full(len(truth), np.nan)
        pred_set = np.full(len(truth), -1)
        spent = 0
        if method == "tt_bcc":
            raw_y, confidence, public = raw, gap, decision
            shift_stat, pred_set, spent = shift, mask, session["requests"]
        elif method == "sanitized_noadapt":
            raw_y, confidence, public = raw, gap, raw
        elif method == "selftrain":
            raw_y, confidence, public, drift = pseudo, self_gap, pseudo, displacement
        else:
            raw_y, confidence = baselines[method].predict(test)
            public = raw_y
        key = dict(seed=seed, regime=regime, method=method)
        all_metrics.append(dict(**key, **metrics(truth, raw_y, public, pred_set, drift, spent)))
        curves.extend(dict(**key, **row) for row in coverage_curve(truth, raw_y, public, confidence))
        for i, label in enumerate(truth):
            writer.writerow((seed, regime, i, label, method, raw_y[i], public[i], float(confidence[i]),
                             float(shift_stat[i]) if method == "tt_bcc" else "", float(drift[i]), spent,
                             int(pred_set[i]) if method == "tt_bcc" else "",
                             thresholds[0] if method == "tt_bcc" else ""))


def resources(fitted, seed, transform=features):
    train, y, x, model, thresholds, baselines = fitted
    rows = []
    order = np.random.default_rng(np.random.SeedSequence([seed, 103])).permutation(METHODS)
    for method in order:
        if method in baselines:
            predictor = baselines[method].predict
            size = baselines[method].parameter_bytes()
        elif method == "selftrain":
            st = SelfTrainer(x, y)
            predictor = lambda h: st.predict(transform(h))
            size = st.parameter_bytes()
        elif method == "tt_bcc":
            predictor = lambda h: model.predict(transform(h), *thresholds)
            size = model.parameter_bytes()
        else:
            predictor = lambda h: model.score(transform(h))
            size = model.parameter_bytes() - 16
        for win in train[:4]:
            predictor(win[None])
        samples = []
        for _ in range(4):
            for win in train[:32]:
                start = time.perf_counter_ns()
                predictor(win[None])
                samples.append((time.perf_counter_ns() - start) * 1e-3)
        rows.append(dict(seed=seed, regime="host", method=method, model_parameter_bytes=size, host_median_us=float(np.median(samples)),
                         host_p95_us=float(np.quantile(samples, .95)), host_windows=len(samples),
                         host_machine=platform.machine(), host_system=platform.system(),
                         python=platform.python_version(), numpy=np.__version__))
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seeds", type=int, default=24)
    ap.add_argument("--first-seed", type=int, default=4100)
    ap.add_argument("--output-dir", type=Path, help="output directory (closure ablation defaults to results/closure_only)")
    ap.add_argument("--closure-only", action="store_true", help="replay the exploratory ten-feature closure ablation")
    args = ap.parse_args()
    if args.seeds <= 0 or args.first_seed < 0:
        ap.error("positive seed count and nonnegative first seed required")
    transform = closure_only if args.closure_only else features
    names = FEATURE_NAMES[:10] if args.closure_only else FEATURE_NAMES
    dest = args.output_dir or (ROOT / "results" / "closure_only" if args.closure_only else ROOT / "results")
    dest.mkdir(parents=True, exist_ok=True)
    rows, curves, sessions, timings = [], [], [], []
    with (dest / "trials.csv.gz").open("wb") as raw_file:
        with gzip.GzipFile(fileobj=raw_file, filename="", mode="wb", mtime=0, compresslevel=6) as binary:
            with io.TextIOWrapper(binary, encoding="utf-8", newline="") as stream:
                writer = csv.writer(stream, lineterminator="\n")
                writer.writerow(TRIAL_FIELDS)
                for seed in range(args.first_seed, args.first_seed + args.seeds):
                    fitted = fit(seed, transform)
                    if seed == args.first_seed:
                        exported = fitted[3].export(*fitted[4], seed, names)
                        (dest / "model.json").write_text(json.dumps(exported, indent=2) + "\n")
                    for regime in REGIMES:
                        evaluate_regime(seed, regime, fitted, writer, rows, curves, sessions, transform)
                    timings.extend(resources(fitted, seed, transform))
                    print(f"finished world {seed}", flush=True)
    write_csv(dest / "experiment_metrics.csv", rows)
    write_csv(dest / "experiment_coverage.csv", curves)
    write_csv(dest / "experiment_sessions.csv", sessions)
    aggregate(rows, dest)
    aggregate_resources(timings, dest)
    config = dict(first_seed=args.first_seed, seeds=args.seeds, methods=METHODS, regimes=REGIMES,
                  classes=CLASSES, train_per_class=TRAIN_PER_CLASS, cal_count=CAL_COUNT, feature_names=names,
                  scored_per_present_class=TEST_PER_CLASS, alpha=ALPHA, shift_alpha=SHIFT_ALPHA,
                  query_cap=BUDGET, pilot_count=PILOT_COUNT, pilot_alarm_trigger_count=TRIGGER_COUNT,
                  prototype_update_rate=0., packet_hz=4., window_packets=32, tone_count=52,
                  carrier_hz=2437e6, tone_spacing_hz=312500,
                  streams={"fit":11, "calibration":12, "pilot":21, "audit":31, "score":41},
                  bootstrap_seed=5343, bootstrap_resamples=4096, sign_flip_resamples=32768,
                  holm_family="six baseline contrasts within each endpoint and regime",
                  difference="TT-BCC minus baseline on available paired worlds",
                  missing="empty CSV cell for undefined metrics (including no accepted known windows)",
                  provenance="ShiftProof-CSI synthetic simulator, comparators and statistical protocol",
                  python=platform.python_version(), numpy=np.__version__)
    config["files_sha256"] = {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest()
                              for p in (ROOT / "scripts/run_experiments.py", ROOT / "scripts/rf_reference.py",
                                        *(ROOT/"experiments"/f for f in ("simulator.py", "baselines.py",
                                                                         "statistics.py", "controller.py")))}
    (dest / "experiment_config.json").write_text(json.dumps(config, indent=2) + "\n")
    print(f"saved {len(rows)} world/regime/method rows in {dest}", flush=True)


if __name__ == "__main__":
    main()
