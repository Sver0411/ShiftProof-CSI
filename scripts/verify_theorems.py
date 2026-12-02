#!/usr/bin/env python3
"""Reproduce the finite numerical witnesses in docs/THEORY_AND_PROOFS.md."""
import argparse
import itertools
import json
import math
from pathlib import Path
import sys

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from experiments.controller import ALPHA, SHIFT_ALPHA, FrozenModel, quantile
from experiments.simulator import labels_for, simulate
from scripts.rf_reference import BINS, FS, N, TONES, features, packet_channels, temporal_features

SEED = 648723
TIME = np.arange(N) / FS


def require(condition, description):
    if not condition:
        raise AssertionError(description)


def maxabs(x):
    return float(np.max(abs(x)))


def physical_path(displacement):
    # Length change expressed as carrier phase. k-dependence is affine for one reflector.
    return np.exp(1j * (0.094 * TONES + displacement[:, None] * (1 + 0.00013 * TONES)))


def motions():
    return (
        0.85 * np.sin(2 * np.pi * 0.28 * TIME + 0.16),
        1.55 * np.sin(2 * np.pi * 0.92 * TIME),
        1.7 * (1 + np.tanh((TIME - 3.75) / 0.32)),
    )


def invariance_check(rng):
    shape = (64, N, len(TONES))
    h = rng.normal(size=shape) + 1j * rng.normal(size=shape)
    h[::2, :2, :26] = 0
    h[::3, 8:12, 26:] = 0
    h[::7, 17, :] = 0
    h[::5, :, ::6] = 0
    gains = 10.0 ** rng.uniform(-3, 3, size=(*shape[:2], 1))
    phi = rng.uniform(-np.pi, np.pi, size=gains.shape) + 2 * np.pi * 2.7 * TIME[:, None]
    beta = rng.uniform(-2.7, 2.7, size=gains.shape)
    g = gains * np.exp(1j * (phi + beta * TONES))
    x, xg = packet_channels(h), packet_channels(g * h)
    mask_error = maxabs(xg - x)
    feature_error = maxabs(features(g * h) - features(h))
    dc = rng.normal(size=(len(x), 1, x.shape[-1]))
    dc_error = maxabs(temporal_features(x + dc) - temporal_features(x))
    require(max(mask_error, feature_error, dc_error) < 1e-12, "nuisance or DC identity")

    p = np.stack([physical_path(m) for m in motions()])
    invisible = maxabs(features(p))
    static = 0.76 * np.exp(-0.039j * TONES)
    rf_delta = maxabs(features(p[0] + static) - features(p[0]))
    require(invisible < 1e-12 and rf_delta > 0.02, "RF counterexample")
    # Known coherent calibration observations allow subtraction in the current gauge.
    pilot = 1.3 * np.exp(0.012j * TONES)
    observed_pilot = g * pilot
    corrected = (g * (h + static) - observed_pilot * (static / pilot)) / (observed_pilot / pilot)
    # Zero masks are discrete. Restore a receiver-supplied mask explicitly.
    corrected[h == 0] = 0
    calibrated_error = maxabs(features(corrected) - features(h))
    require(calibrated_error < 1e-12, "coherent reference recovery")

    # D T_s D^{-1} T_{-s} translates only one chosen row.
    sample = h[1, :5].copy()
    destination = h[3, :5]
    for i in range(len(sample)):
        s = destination[i] - sample[i]
        d = np.ones((len(sample), 1))
        d[i] = 2
        sample = d * ((sample - s) / d + s)
    commutator_error = maxabs(sample - destination)
    require(commutator_error < 2e-13, "row translation construction")
    return dict(invariance_tolerance=1e-12, windows=len(h), packets=len(h) * N, tested_gain_range=[float(gains.min()), float(gains.max())],
                held_channel_max_abs_error=mask_error, feature_max_abs_error=feature_error,
                postclosure_dc_max_abs_error=dc_error, pure_path_three_labels_max_feature=invisible,
                additive_static_rf_max_feature_change=rf_delta, same_gauge_reference_max_error=calibrated_error,
                transitive_commutator_witness_max_error=commutator_error)


def cr_check():
    # A scalar observable channel with unknown offset and two unknown quadratures.
    a, b, sigma = 0.8, 0.3, 0.18
    rows = []
    for freq in [0.15, 0.275, 0.4]:
        def design(f):
            angle = 2 * np.pi * f * TIME
            return np.column_stack((np.ones(N), np.cos(angle), np.sin(angle)))

        base = design(freq)
        coeff = [0.27, a, b]
        truth = base @ coeff
        derivative = 2 * np.pi * TIME * (-a * base[:, 2] + b * base[:, 1])
        residual = derivative - base @ np.linalg.lstsq(base, derivative, rcond=None)[0]
        information = np.sum(residual**2) / sigma**2

        # Curvature of noise-free profiled negative Gaussian log likelihood.
        def loss(f):
            model = design(f)
            error = truth - model @ np.linalg.lstsq(model, truth, rcond=None)[0]
            return np.sum(error**2) / (2 * sigma**2)

        step = 1e-6
        curvature = (loss(freq + step) + loss(freq - step) - 2 * loss(freq)) / step**2
        relative = float(abs(curvature / information - 1))
        require(relative < 1e-7 and information > 0, "profile Fisher curvature")
        rows.append(dict(frequency_hz=freq, fisher_information_per_hz_squared=float(information),
                         cr_sd_floor_hz=float(1 / np.sqrt(information)), curvature_relative_error=relative))

    # Three fully specified visible two-path templates and a finite respiration bank.
    freq_grid = np.linspace(0.15, 0.40, 26)
    static = 0.76 * np.exp(-0.039j * TONES)
    bank = [physical_path(0.85 * np.sin(2 * np.pi * f * TIME + 0.16)) + static for f in freq_grid]
    bank.extend(physical_path(m) + static for m in motions()[1:])
    signatures = features(np.stack(bank))
    distances = np.linalg.norm(signatures[:-2, None] - signatures[None, -2:], axis=-1)
    walk_fall = float(np.linalg.norm(signatures[-1] - signatures[-2]))
    minimum = min(float(distances.min()), walk_fall)
    require(minimum > 1e-3, "visible finite template class separation")
    # Cover the entire f interval with a deterministic Lipschitz remainder on peak energy.
    grid = np.linspace(0.15, 0.4, 6251)
    grid_peak = 0.
    for batch in np.array_split(grid, 100):
        wave = 0.85 * np.sin(2 * np.pi * batch[:, None] * TIME + 0.16)
        path_phase = 0.094 * TONES + wave[..., None] * (1 + 0.00013 * TONES)
        peak = features(np.exp(1j * path_phase) + static)[:, 8]
        grid_peak = max(grid_peak, float(peak.max()))
    gain = np.sqrt(2) * 4 * (1 + 0.00013 * max(abs(TONES))) / (1 - 0.76)
    x_lipschitz = float(gain * 0.85 * 2 * np.pi * max(TIME))
    radius = (grid[-1] - grid[0]) / (2 * (len(grid) - 1))
    eta = x_lipschitz * radius
    peak_upper = grid_peak + 4 * (2 * np.sqrt(2)) * eta + 4 * eta**2
    peak_gap = min(signatures[-1, 8], signatures[-2, 8]) - peak_upper
    require(peak_gap > 0, "continuous respiration-family peak separation")
    return dict(N=N, fs_hz=FS, scalar_model_quadratures=[a, b], scalar_noise_sd=sigma, information=rows,
                respiration_bank_hz=freq_grid.tolist(), min_resp_walk_distance=float(distances[:, 0].min()),
                min_resp_fall_distance=float(distances[:, 1].min()), walk_fall_distance=walk_fall,
                sufficient_feature_noise_l2_radius_strict=minimum / 2,
                continuous_family=dict(grid_points=len(grid), max_frequency_gap_to_grid_hz=float(radius),
                                       x_lipschitz_per_hz=x_lipschitz, max_resp_grid_peak=grid_peak,
                                       resp_peak_upper=float(peak_upper), walk_peak=float(signatures[-2, 8]),
                                       fall_peak=float(signatures[-1, 8]), peak_gap_lower=float(peak_gap),
                                       sufficient_feature_noise_l2_radius_strict=float(min(peak_gap, walk_fall)/2)))


def goertzel_power(x):
    # Independent recurrence, compared with the FFT implementation used by the experiments.
    coef = 2 * np.cos(2 * np.pi * BINS[:, None] / N)
    s1 = np.zeros((len(BINS), x.shape[1]))
    s2 = s1.copy()
    for sample in x:
        s2, s1 = s1, sample + coef * s1 - s2
    return np.sum(s1**2 + s2**2 - coef * s1 * s2, axis=-1) / N**2


def compression_check(rng):
    phase = np.pi * 2 * np.arange(N) / N
    x = np.column_stack([0.72 * np.cos(2 * phase + 0.3) + 0.21 * np.cos(6 * phase),
                         0.43 * np.sin(5 * phase + 0.6), 0.12 * np.cos(11 * phase), 0.09 * np.cos(4 * phase)])
    x += 0.04 * rng.normal(size=x.shape)
    x -= np.mean(x, axis=0)
    z = np.fft.fft(x, axis=0) / N
    keep = np.r_[BINS, N - BINS]
    missing = np.ones(N, bool)
    missing[keep] = False
    missing[0] = False
    tail = float(np.sum(abs(z[missing])**2))
    z_projected = z.copy()
    z_projected[missing] = 0
    residual = x - np.fft.ifft(N * z_projected, axis=0).real
    mse = float(np.sum(residual**2) / N)
    measured = temporal_features(x)
    err = maxabs(goertzel_power(x) - measured[:len(BINS)])
    require(abs(tail - mse) < 1e-13 and err < 1e-13, "sparse Parseval and Goertzel identities")

    delta = 0.002 * rng.normal(size=x.shape)
    changed = temporal_features(x + delta)
    eta = float(np.linalg.norm(delta, axis=1).max())
    amp = float(np.linalg.norm(x, axis=1).mean())
    d = float(np.linalg.norm(np.diff(x, axis=0), axis=1).max())
    power_bound = 2 * amp * eta + eta**2
    envelope_bound = 4 * d * eta + 4 * eta**2
    total_floor = min(measured[-3], changed[-3]) * (N - 1)
    ratio_bound = min(1, N * envelope_bound / total_floor)
    actual = abs(changed - measured)
    require(max(actual[:len(BINS)]) <= power_bound and max(actual[-3:-1]) <= envelope_bound
            and actual[-1] <= ratio_bound, "power or envelope perturbation bound")

    abyss = np.zeros_like(x)
    abyss[:, 0] = np.cos(6 * phase)
    blind = temporal_features(abyss)
    reverse_error = maxabs(measured - temporal_features(x[::-1]))
    # An unknown mask can be identical under different motions, e.g. every sample lost.
    require(max(blind[:len(BINS)]) < 1e-25 and blind[-3] > 0.1 and reverse_error < 1e-13,
            "spectral null or time-reversal witness")
    # Two omitted rotating tones can share every output while their full spectra are disjoint.
    def omitted_circle(m):
        a = 0.25 / (2 * np.sin(np.pi * m / N))
        return a * np.stack([np.cos(m * phase), np.sin(m * phase)], axis=-1)
    circles = [omitted_circle(m) for m in (4, 6)]
    collision_error = maxabs(temporal_features(circles[0]) - temporal_features(circles[1]))
    spectra = [np.sum(abs(np.fft.rfft(c, axis=0))**2, axis=-1) for c in circles]
    tv = float(np.sum(abs(spectra[0] / spectra[0].sum() - spectra[1] / spectra[1].sum())) / 2)
    require(collision_error < 1e-13 and abs(tv - 1) < 1e-13, "disjoint spectra collide")
    # The peak fraction can jump near its absolute energy floor.
    step = np.zeros((N, 2))
    step[1:, 0] = 1e-12
    lower, upper = temporal_features(0.99 * step), temporal_features(1.01 * step)
    require(lower[-1] == 0 and upper[-1] == 1, "peak-fraction branch crossing")
    return dict(near_floor_trace_change=maxabs(0.02 * step), near_floor_peak_fraction_change=float(upper[-1] - lower[-1]),
                omitted_spectra_collision_max_error=collision_error, omitted_spectra_tv=tv,
                kept_positive_bins=BINS.tolist(), goertzel_fft_max_abs_error=err, omitted_two_sided_energy=tail,
                reconstruction_time_average_sq_error=mse, omitted_fraction=tail / float(np.sum(abs(z)**2)),
                input_max_row_perturbation=eta, max_bin_power_error=float(max(actual[:len(BINS)])),
                bin_power_bound=power_bound, max_mean_or_peak_error=float(max(actual[-3:-1])),
                mean_and_peak_bound=envelope_bound, peak_fraction_error=float(actual[-1]),
                peak_fraction_bound=float(ratio_bound), omitted_tone_max_recorded_power=float(max(blind[:len(BINS)])),
                omitted_tone_mean_increment=float(blind[-3]), time_reversal_feature_error=reverse_error)


def dense_features(x):
    """Full positive-frequency power mass and the three unchanged envelopes, by group."""
    groups = []
    for channels in (x[..., :4], x[..., 4:]):
        coeff = np.fft.rfft(channels, axis=1)[:, 1:] / N
        power = np.sum(abs(coeff)**2, axis=-1)
        power[:, :-1] *= 2  # Real channels have paired conjugate frequencies except Nyquist.
        groups.extend([power, temporal_features(channels)[:, -3:]])
    return np.concatenate(groups, axis=1)


def margin_check():
    seed = 4100
    train_y = labels_for(seed, 11, "source", per_class=32)
    cal_y = labels_for(seed, 12, "source", count=80)
    test_y = labels_for(seed, 41, "source", per_class=16)
    train_x = packet_channels(simulate(seed, "source", train_y, 11))
    cal_x = packet_channels(simulate(seed, "source", cal_y, 12))
    test_x = packet_channels(simulate(seed, "source", test_y, 41))

    # Dense and compressed scores share the same fitted weights and biases.
    dense_model = FrozenModel(dense_features(train_x), train_y)
    dense = dense_features(test_x)
    kept = np.tile(np.r_[np.isin(np.arange(1, N // 2 + 1), BINS), [True]*3], 2)
    projected = dense.copy()
    projected[:, ~kept] = 0
    omitted = dense[:, ~kept]
    coefficients = 2 * abs(dense_model.centroids[:, None] - dense_model.centroids) / dense_model.scale
    tail_coef = coefficients[..., ~kept]
    # A pairwise affine score loses at most the coefficient-weighted omitted power.
    pair_bounds = np.einsum("wu,yju->wyj", omitted, tail_coef)
    tight_bound = pair_bounds.max(axis=-1)
    tail_mass_bound = omitted.sum(axis=1)[:, None] * tail_coef.max(axis=(1, 2))
    dense_change = abs(dense_model.score(dense)[3] - dense_model.score(projected)[3])
    tol = 1e-9
    dense_violations = int(np.count_nonzero((dense_change > tight_bound + tol) |
                                           (tight_bound > tail_mass_bound + tol)))

    # Fit the deployed 20-coordinate model using the canonical source split.
    model = FrozenModel(temporal_features(train_x), train_y)
    qc, qs = model.calibrate(temporal_features(cal_x), cal_y)
    observed = temporal_features(test_x)
    rng = np.random.default_rng(SEED + 11)
    perturbed = temporal_features(test_x + rng.normal(0, 1e-5, test_x.shape))
    dz = (perturbed - observed) / model.scale
    pair_coef = 2 * abs(model.centroids[:, None] - model.centroids)
    cap = np.einsum("wu,yju->wyj", abs(dz), pair_coef).max(axis=-1)
    _, _, shift, scores = model.score(observed)
    _, _, shifted, changed = model.score(perturbed)
    score_error = abs(changed - scores)
    margin_violations = int(np.count_nonzero(score_error > cap + tol))
    z = (observed - model.mean) / model.scale
    radii = np.linalg.norm(z[:, None, :] - model.centroids, axis=-1).max(axis=1)
    dz_norm = np.linalg.norm(dz, axis=1)
    shift_cap = 2 * radii * dz_norm + dz_norm**2
    shift_violations = int(np.count_nonzero(abs(shifted - shift) > shift_cap + tol))
    require(all(np.isfinite(v).all() for v in [dense_change, tight_bound, tail_mass_bound, score_error,
                                                cap, shift, shifted, shift_cap]), "nonfinite margin comparison")
    certified = (abs(scores - qc) > cap + tol).all(axis=1) & (abs(shift - qs) > shift_cap + tol)
    _, _, before, _, mask_before = model.predict(observed, qc, qs)
    _, _, after, _, mask_after = model.predict(perturbed, qc, qs)
    different = (before != after) | (mask_before != mask_after) | ((shift > qs) != (shifted > qs))
    gate_violations = int(np.count_nonzero(certified & different))
    totals = dense_violations + margin_violations + shift_violations + gate_violations
    require(totals == 0 and np.any(certified), "dense or deployed margin distortion")
    return dict(model_world=seed, windows=len(test_y), classes=model.centroids.shape[0],
                sparse_dense_max_score_change=maxabs(dense_change), weighted_tail_max_bound=maxabs(tight_bound),
                tail_mass_max_bound=maxabs(tail_mass_bound), sparse_dense_bound_violations=dense_violations,
                deployed_max_score_change=maxabs(score_error), deployed_max_score_bound=maxabs(cap),
                deployed_score_bound_violations=margin_violations, shift_score_bound_violations=shift_violations,
                gate_certified_windows=int(certified.sum()), gate_certified_violations=gate_violations,
                total_bound_violations=totals, rounding_tolerance=tol)


def risk_check(rng):
    # Evaluate the complete prediction gate with each of 25 points as the held-out point.
    labels = np.repeat(np.arange(4), 25)
    centers = np.eye(4, 20)
    train = centers[labels] + rng.normal(0, 0.18, (len(labels), 20))
    model = FrozenModel(train, labels)
    ys = rng.integers(0, 4, 25)
    xs = centers[ys] + rng.normal(0, 0.36, (len(ys), 20))
    wrong, accept, excluded, alarms = 0, 0, 0, 0
    for i in range(len(ys)):
        audit = np.arange(len(ys)) != i
        qc, qs = model.calibrate(xs[audit], ys[audit])
        _, _, decisions, _, masks = model.predict(xs[i:i + 1], qc, qs)
        accept += int(decisions[0] >= 0)
        wrong += int(decisions[0] >= 0 and decisions[0] != ys[i])
        excluded += int((int(masks[0]) & (1 << int(ys[i]))) == 0)
        alarms += int(decisions[0] == -2)
    require(wrong <= excluded <= 2 and alarms <= 1 and accept > 0, "joint or shift rank bound")
    tied = np.repeat([0., 1., 2., 3., 4.], 5)
    tied_excluded = sum(value > quantile(np.delete(tied, i), ALPHA) for i, value in enumerate(tied))
    require(tied_excluded <= 2 and math.isinf(quantile([1., 2.], SHIFT_ALPHA)), "ties or tiny audit rank")

    # Symmetric centers. A rare label flip can concentrate all wrong cases among accepts.
    exact_model = FrozenModel(centers, np.arange(4))
    toy_x = np.tile(centers[0], (25, 1))
    toy_y = np.r_[np.zeros(23, int), np.ones(2, int)]
    rare_accept = rare_wrong = 0
    for i in range(len(toy_y)):
        audit = np.arange(len(toy_y)) != i
        qc, qs = exact_model.calibrate(toy_x[audit], toy_y[audit])
        decision = exact_model.predict(toy_x[i:i+1], qc, qs)[2][0]
        rare_accept += int(decision >= 0)
        rare_wrong += int(decision >= 0 and decision != toy_y[i])
    require(rare_accept == rare_wrong == 2, "selective risk concentration")
    # Equidistant classes zero and one have equal margin zero. Neither can be a singleton.
    midpoint = np.array([(centers[0] + centers[1]) / 2])
    _, _, shift_at_tie, tied_scores = exact_model.score(midpoint)
    require(np.array_equal(tied_scores[0, :2], [0., 0.]) and min(tied_scores[0, 2:]) > 0,
            "exact two-class distance tie")
    for threshold, correct_mask in [(-1., 0), (0., 3)]:
        _, _, dec, _, mask = exact_model.predict(midpoint, threshold, shift_at_tie[0])
        require(dec[0] == -1 and mask[0] == correct_mask, "tie or class-threshold inclusion")
    _, _, above_shift, _, _ = exact_model.predict(midpoint, 0., np.nextafter(shift_at_tie[0], -np.inf))
    require(above_shift[0] == -2, "strict shift threshold")
    # Exact finite nonexchangeable law on a small score vector, including all assignments.
    perms = list(itertools.permutations(range(5)))
    drift = 0.35
    law = {p: (1 - drift) / len(perms) + (drift / 24 if p[-1] == 4 else 0.) for p in perms}
    tvs = []
    for i in range(5):
        def swap(p):
            v = list(p)
            v[i], v[-1] = v[-1], v[i]
            return tuple(v)
        tvs.append(sum(abs(m - law[swap(p)]) for p, m in law.items()) / 2)
    miss = sum(m for p, m in law.items() if p[-1] == 4)
    penalty = sum(tvs) / len(tvs)
    require(abs(miss - (0.2 + penalty)) <= 1e-12, "swap penalty equality witness")
    return dict(audit=24, assignments=len(ys), alpha_class=ALPHA, alpha_shift=SHIFT_ALPHA,
                leave_one_out_accepted=accept, leave_one_out_wrong_singletons=wrong,
                leave_one_out_true_labels_excluded=excluded, leave_one_out_shift=alarms,
                observed_selective_error=wrong / accept, rank_upper_bound_on_selective_error=min(1, 2 / accept),
                tied_true_scores_excluded=int(tied_excluded), nominal_shift_exceedance_bound=1/25,
                rare_label_witness_accepted=rare_accept, rare_label_witness_wrong=rare_wrong,
                exact_class_and_shift_threshold_ties_verified=True,
                small_nonexchangeable_example=dict(permutations=len(law), nominal=0.2, miscoverage=miss,
                                                  mean_swap_tv=penalty, adjusted_bound=0.2+penalty))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", type=Path, default=ROOT / "results" / "theorems.json")
    args = ap.parse_args()
    rng = np.random.default_rng(SEED)
    result = dict(seed=SEED, data="analytic synthetic witnesses", invariance=invariance_check(rng),
                  identifiability=cr_check(), compression=compression_check(rng), selective_risk=risk_check(rng), margin_distortion=margin_check(),
                  all_checks_passed=True)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    print(args.output)


if __name__ == "__main__":
    main()
