"""Metric definitions and paired statistics from the common ShiftProof-CSI benchmark.

Seed is the independent unit for intervals and paired comparisons.
"""
import csv
import math

import numpy as np

from experiments.simulator import REGIMES

METHODS = ("tt_bcc", "raw_amplitude", "unwrapped_phase", "pca_linear",
           "spectrogram_mlp", "sanitized_noadapt", "selftrain")
OUTCOMES = ("macro_f1", "fall_recall", "false_alarm_rate", "coverage",
            "accepted_accuracy", "public_macro_f1", "public_fall_recall",
            "public_false_alarm_rate", "accuracy", "wrong_and_accepted",
            "set_miscoverage", "shift_fraction", "queries", "max_drift")


def div(a, b):
    return float(a)/b if b else float("nan")


def macro(y, guess):
    scores = []
    for klass in np.unique(y[y >= 0]):
        tp = np.sum((y == klass) & (guess == klass))
        scores.append(div(2*tp, np.sum(y == klass) + np.sum(guess == klass)))
    return float(np.mean(scores)) if scores else float("nan")


def metrics(y, raw, decision, mask, drift, spent):
    accepted = decision >= 0
    inside = y >= 0
    fall = y == 3
    nonfall = ~fall
    size = len(y)
    valid_mask = inside & (mask >= 0)
    hits = ((1 << np.maximum(y, 0)) & mask) > 0
    return dict(n=size, n_accepted=int(accepted.sum()), macro_f1=macro(y, raw),
                fall_recall=div(np.sum(fall & (raw == 3)), sum(fall)),
                false_alarm_rate=div(np.sum(nonfall & (raw == 3)), sum(nonfall)),
                coverage=float(accepted.mean()),
                accepted_accuracy=div(np.sum(inside & (decision == y) & accepted), sum(accepted & inside)),
                public_macro_f1=macro(y, decision),
                public_fall_recall=div(np.sum(fall & (decision == 3)), sum(fall)),
                public_false_alarm_rate=div(np.sum(nonfall & (decision == 3)), sum(nonfall)),
                accuracy=div(np.sum((raw == y) & inside), sum(inside)),
                wrong_and_accepted=div(np.sum(accepted & inside & (decision != y)), sum(inside)),
                set_miscoverage=div(np.sum(valid_mask & ~hits), sum(valid_mask)),
                shift_fraction=float(np.mean(decision == -2)),
                queries=int(spent), max_drift=float(np.max(drift)))


def coverage_curve(y, raw, decision, confidence):
    order = np.argsort(-confidence, kind="stable")
    rows = []
    for curve in ("forced_ranked", "gate_tightened"):
        eligible = order if curve == "forced_ranked" else order[decision[order] >= 0]
        for level in range(1, 11):
            keep = eligible[:math.ceil(len(eligible)*level/10)]
            known = keep[y[keep] >= 0]
            rows.append(dict(curve=curve, retained_fraction=level/10,
                             coverage=div(len(keep), len(y)), accepted_accuracy=div(
                                 sum(raw[known] == y[known]), len(known))))
    return rows


def write_csv(path, rows):
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: ("" if isinstance(v, (float, np.floating)) and not np.isfinite(v) else v)
                             for k, v in row.items()})


def holm(rows):
    valid = sorted((r for r in rows if np.isfinite(r["p"])), key=lambda r: r["p"])
    previous = 0.
    for rank, row in enumerate(valid):
        previous = max(previous, min(1., (len(valid)-rank)*row["p"]))
        row["p_holm"] = previous
    return rows


def seed_inference(bootstrap_count=4096, permutation_count=32768):
    rng = np.random.default_rng(5343)
    sample_cache = {}

    def sample(n):
        if n not in sample_cache:
            sample_cache[n] = (rng.integers(0, n, (bootstrap_count, n)),
                               rng.choice([-1., 1.], (permutation_count, n)))
        return sample_cache[n]

    def interval(vec):
        if not len(vec):
            return (float("nan"),)*3
        means = vec[sample(len(vec))[0]].mean(axis=1)
        return float(vec.mean()), *np.quantile(means, [.025, .975])

    def sign_flip(diff):
        if not len(diff):
            return float("nan")
        simulated = abs((sample(len(diff))[1] * diff).mean(axis=1))
        return (1 + np.count_nonzero(simulated >= abs(diff.mean())-1.e-15)) / (permutation_count+1)

    return interval, sign_flip


def aggregate(rows, output):
    interval, sign_flip = seed_inference()
    seeds = sorted({row["seed"] for row in rows})
    records = {(r["seed"], r["regime"], r["method"]): r for r in rows}
    summaries, comparisons = [], []
    for rg in REGIMES:
        for metric in OUTCOMES:
            family = []
            reference = np.array([records[s, rg, "tt_bcc"][metric] for s in seeds])
            for method in METHODS:
                vals = np.array([records[s, rg, method][metric] for s in seeds])
                valid = vals[np.isfinite(vals)]
                mean, lo, hi = interval(valid)
                summaries.append(dict(regime=rg, method=method, metric=metric, mean=mean,
                                      ci_low=lo, ci_high=hi, n_seeds=len(valid)))
                if method == "tt_bcc":
                    continue
                diff = reference - vals
                diff = diff[np.isfinite(diff)]
                delta, dlo, dhi = interval(diff)
                p = sign_flip(diff)
                family.append(dict(regime=rg, metric=metric, baseline=method,
                                   delta_tt_minus_baseline=delta, ci_low=dlo, ci_high=dhi,
                                   p=p, p_holm=float("nan"), n_pairs=len(diff)))
            comparisons.extend(holm(family))
    write_csv(output / "experiment_summary.csv", summaries)
    write_csv(output / "experiment_comparisons.csv", comparisons)


def aggregate_resources(rows, output):
    """Host execution times vary by run. Keep them apart from deterministic scores."""
    interval, sign_flip = seed_inference()
    seeds = sorted({r["seed"] for r in rows})
    lookup = {(r["seed"], r["method"]): r for r in rows}
    outcomes = ("model_parameter_bytes", "host_median_us", "host_p95_us")
    summaries, comparisons = {}, []
    for metric in outcomes:
        ref = np.array([lookup[s, "tt_bcc"][metric] for s in seeds])
        family = []
        for method in METHODS:
            row = summaries.setdefault(method, dict(lookup[seeds[0], method]))
            vals = np.array([lookup[s, method][metric] for s in seeds])
            average, lower, upper = interval(vals)
            row[metric] = average if metric.startswith("host_") else int(average)
            row[metric+"_ci_low"], row[metric+"_ci_high"] = lower, upper
            if method != "tt_bcc":
                delta, dlo, dhi = interval(ref-vals)
                family.append(dict(metric=metric, baseline=method, delta_tt_minus_baseline=delta,
                                   ci_low=dlo, ci_high=dhi, p=sign_flip(ref-vals),
                                   p_holm=float("nan"), n_pairs=len(seeds)))
        comparisons.extend(holm(family))
    for row in summaries.values():
        row.pop("seed")
        row["host_windows"] *= len(seeds)
        row["n_seeds"] = len(seeds)
    write_csv(output / "experiment_resource_seeds.csv", rows)
    write_csv(output / "experiment_resources.csv", list(summaries.values()))
    write_csv(output / "experiment_resource_comparisons.csv", comparisons)
