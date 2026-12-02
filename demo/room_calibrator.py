#!/usr/bin/env python3
"""Room-specific calibration & dual-rate (4s rolling + 8s 48-dim) classifier for ShiftProof-CSI."""
import json
import math
from pathlib import Path
import time

CLASSES = ("empty", "breathing", "walking", "fall")
CLASS_ZH = {
    "empty": "空房间",
    "breathing": "静坐呼吸",
    "walking": "房间走动",
    "fall": "跌倒 / 强冲击",
    "withhold": "安全拒识",
}


def _mean(xs):
    return sum(xs) / len(xs) if xs else 0.0


def _std(xs, mu=None):
    if len(xs) < 2:
        return 0.0
    m = _mean(xs) if mu is None else mu
    return math.sqrt(sum((x - m) ** 2 for x in xs) / len(xs))


def _median(xs):
    if not xs:
        return 0.0
    s = sorted(xs)
    n = len(s)
    return s[n // 2] if n % 2 else 0.5 * (s[n // 2 - 1] + s[n // 2])


def extract_fast_features(slot_window):
    """Extract 8 physically meaningful RF-sanitized features from 12..16 recent 4 Hz slots (3-4 s)."""
    valid = [s for s in slot_window if s.get("present") and s.get("valid")]
    if len(valid) < 8:
        return None
    incs = [max(0.0, float(s["inc"])) for s in valid]
    t0 = [float(s["tilt0"]) for s in valid]
    t1 = [float(s["tilt1"]) for s in valid]

    m_inc = _mean(incs)
    mx_inc = max(incs)
    med_inc = _median(incs)
    tail_inc = _mean(incs[-4:])
    peak_ratio = (mx_inc + 1e-6) / (med_inc + 1e-6)
    settle_ratio = (tail_inc + 1e-6) / (mx_inc + 1e-6)
    tilt_spread = _std(t0) + _std(t1)
    tilt_shift = abs(_mean(t0[-4:]) - _mean(t0[:4])) + abs(_mean(t1[-4:]) - _mean(t1[:4]))
    active_frac = sum(1 for v in incs if v >= 0.004) / len(incs)

    return [
        math.log10(m_inc + 1e-6),
        math.log10(mx_inc + 1e-6),
        math.log10(med_inc + 1e-6),
        math.log10(peak_ratio),
        math.log10(settle_ratio),
        math.log10(tilt_spread + 1e-4),
        math.log10(tilt_shift + 1e-4),
        active_frac,
    ]


def _fit_gaussian_model(samples_by_class, use_asinh=False, floor_std=0.25, temp=1.0):
    """Fit regularized diagonal-covariance prototype classifier with pooled + class shrinkage."""
    present = [c for c in CLASSES if len(samples_by_class.get(c, [])) >= 1]
    if len(present) < 2:
        return None
    dim = len(samples_by_class[present[0]][0])

    def xf(vec):
        if not use_asinh:
            return list(vec)
        return [math.asinh(v * 5.0) for v in vec]

    all_x = []
    by_c = {}
    for c in present:
        by_c[c] = [xf(v) for v in samples_by_class[c]]
        all_x.extend(by_c[c])

    g_mean = [_mean([v[j] for v in all_x]) for j in range(dim)]
    g_std = [max(_std([v[j] for v in all_x], g_mean[j]), 1e-4) for j in range(dim)]

    # Standardize all vectors
    z_by_c = {
        c: [[(v[j] - g_mean[j]) / g_std[j] for j in range(dim)] for v in vs]
        for c, vs in by_c.items()
    }

    # Class centroids & pooled within-class variance (Fisher-weighted discrimination)
    centroids = {}
    within_var = [0.0] * dim
    total_n = 0
    for c, zs in z_by_c.items():
        mu = [_mean([v[j] for v in zs]) for j in range(dim)]
        centroids[c] = mu
        for v in zs:
            for j in range(dim):
                within_var[j] += (v[j] - mu[j]) ** 2
        total_n += len(zs)

    # Feature precision weights (shrinkage towards 1.0 prevents small-sample overfitting)
    inv_var = []
    for j in range(dim):
        wv = within_var[j] / max(total_n - len(present), 1)
        # Shrink towards floor_std^2
        reg_v = 0.5 * wv + 0.5 * (floor_std ** 2)
        inv_var.append(1.0 / max(reg_v, floor_std ** 2))

    # Normalize weights so average weight is 1.0
    avg_w = _mean(inv_var) or 1.0
    weights = [w / avg_w for w in inv_var]

    # Calibrate per-class typical distance for OOD/withhold threshold
    class_radii = {}
    for c, zs in z_by_c.items():
        mu = centroids[c]
        ds = [sum(weights[j] * (v[j] - mu[j]) ** 2 for j in range(dim)) / dim for v in zs]
        class_radii[c] = max(max(ds) * 2.2, 2.5)

    # Estimate training / LOO accuracy
    correct = 0
    total = 0
    for c, zs in z_by_c.items():
        for idx, v in enumerate(zs):
            best_c, best_d = None, 1e18
            for cand, czs in z_by_c.items():
                if cand == c and len(czs) > 1:
                    # Leave-one-out centroid
                    n = len(czs)
                    mu = [(centroids[cand][j] * n - v[j]) / (n - 1) for j in range(dim)]
                else:
                    mu = centroids[cand]
                d = sum(weights[j] * (v[j] - mu[j]) ** 2 for j in range(dim)) / dim
                if d < best_d:
                    best_d, best_c = d, cand
            if best_c == c:
                correct += 1
            total += 1

    return {
        "dim": dim,
        "use_asinh": use_asinh,
        "classes": present,
        "global_mean": g_mean,
        "global_std": g_std,
        "weights": weights,
        "centroids": centroids,
        "class_radii": class_radii,
        "temp": temp,
        "loo_acc": (correct / total) if total else 0.0,
        "sample_counts": {c: len(samples_by_class.get(c, [])) for c in present},
    }


def predict_gaussian(model, raw_vec, withhold_conf=0.45):
    """Predict class probabilities + OOD distance using a fitted room model."""
    if not model or raw_vec is None or len(raw_vec) != model["dim"]:
        return None
    vec = [math.asinh(v * 5.0) for v in raw_vec] if model.get("use_asinh") else raw_vec
    gm = model["global_mean"]
    gs = model["global_std"]
    w = model["weights"]
    dim = model["dim"]
    z = [(vec[j] - gm[j]) / gs[j] for j in range(dim)]

    dists = {}
    for c in model["classes"]:
        mu = model["centroids"][c]
        dists[c] = sum(w[j] * (z[j] - mu[j]) ** 2 for j in range(dim)) / dim

    temp = max(float(model.get("temp", 1.0)), 0.1)
    min_d = min(dists.values())
    exps = {c: math.exp(-(d - min_d) / temp) for c, d in dists.items()}
    s_exp = sum(exps.values()) or 1.0
    probs = {c: exps[c] / s_exp for c in model["classes"]}

    best_c = max(probs, key=probs.get)
    conf = probs[best_c]
    ood = dists[best_c] > model["class_radii"].get(best_c, 6.0) * 1.8
    public = "withhold" if (ood or conf < withhold_conf) else best_c

    return {
        "public": public,
        "public_zh": CLASS_ZH.get(public, public),
        "proposed": best_c,
        "proposed_zh": CLASS_ZH.get(best_c, best_c),
        "confidence": conf,
        "distance": dists[best_c],
        "ood": ood,
        "probs": {c: probs.get(c, 0.0) for c in CLASSES},
    }


def export_c_header(profile: dict, out_path: Path):
    """Export the calibrated 48-dim room model as a self-contained C header."""
    m = profile.get("full48_model")
    if not m:
        return
    lines = [
        "/* Auto-generated ShiftProof-CSI Room-Calibrated Model Header */",
        f"/* Generated: {time.strftime('%Y-%m-%d %H:%M:%S')} | LOO Acc: {m['loo_acc']*100:.1f}% */",
        "#ifndef SP_ROOM_MODEL_H",
        "#define SP_ROOM_MODEL_H",
        f"#define SP_ROOM_DIM {m['dim']}",
        f"#define SP_ROOM_CLASSES {len(m['classes'])}",
        "static const float sp_room_mean[SP_ROOM_DIM] = {" + ", ".join(f"{x:.6f}f" for x in m["global_mean"]) + "};",
        "static const float sp_room_std[SP_ROOM_DIM] = {" + ", ".join(f"{x:.6f}f" for x in m["global_std"]) + "};",
        "static const float sp_room_weight[SP_ROOM_DIM] = {" + ", ".join(f"{x:.6f}f" for x in m["weights"]) + "};",
    ]
    for idx, c in enumerate(m["classes"]):
        lines.append(
            f"static const float sp_room_centroid_{c}[SP_ROOM_DIM] = {{"
            + ", ".join(f"{x:.6f}f" for x in m["centroids"][c])
            + "};"
        )
    lines.append("#endif /* SP_ROOM_MODEL_H */")
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def train_room_profile(cal_data: dict, save_path: Path, header_path: Path) -> dict:
    """Train both fast 4s-rolling model and 8s 48-dim ShiftProof-CSI room model."""
    fast_samples = {}
    full_samples = {}
    for c in CLASSES:
        entry = cal_data.get(c, {})
        slot_runs = entry.get("slot_runs", [])
        f_list = []
        for run in slot_runs:
            # Sample rolling 16-slot (4 s) windows every 2 slots (0.5 s)
            for end in range(16, len(run) + 1, 2):
                fv = extract_fast_features(run[end - 16 : end])
                if fv is not None:
                    f_list.append(fv)
            # Fallback if run had 10..15 slots
            if not f_list and len(run) >= 10:
                fv = extract_fast_features(run)
                if fv is not None:
                    f_list.append(fv)
        if f_list:
            fast_samples[c] = f_list
        feats48 = entry.get("feat48", [])
        if feats48:
            full_samples[c] = feats48

    fast_model = _fit_gaussian_model(fast_samples, use_asinh=False, floor_std=0.35, temp=0.8)
    full48_model = _fit_gaussian_model(full_samples, use_asinh=True, floor_std=0.45, temp=1.2)

    if not fast_model and not full48_model:
        raise ValueError("至少需要录制 2 个不同动作类别的数据才能校准房间模型。")

    profile = {
        "version": 1,
        "created_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "fast_model": fast_model,
        "full48_model": full48_model,
    }
    save_path.write_text(json.dumps(profile, ensure_ascii=False, indent=2), encoding="utf-8")
    if full48_model:
        export_c_header(profile, header_path)
    return profile
