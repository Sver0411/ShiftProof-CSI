"""Independent binary64 reference for the streaming Track D firmware."""
from dataclasses import dataclass, replace
from functools import lru_cache
import math

import numpy as np

SLOTS = 32
DIRECTION = np.array([1., 0., 0., 1., 0., 0.])
THRESHOLD = math.log(100.)
RHO = .005
RISK = .25


def _median(values, mask, counts):
    """Sort the eight triples, selecting the two central valid elements."""
    ordered = np.sort(np.where(mask, values, np.inf), axis=-1)
    a = np.take_along_axis(ordered, ((counts - 1) // 2)[..., None], -1)[..., 0]
    b = np.take_along_axis(ordered, (counts // 2)[..., None], -1)[..., 0]
    return np.where(np.isfinite(a) & np.isfinite(b), (a + b) / 2, 0.)


def sanitize(windows):
    """Return six packet coordinates, the tilt MAD, and a valid-slot mask."""
    h = np.asarray(windows, dtype=np.complex128)
    if h.ndim != 3 or h.shape[1:] != (32, 52):
        raise ValueError("expected (windows, 32 timestamp slots, 52 occupied tones)")
    h = h.reshape(len(h), 32, 2, 26)
    mag = np.abs(h)
    usable = np.isfinite(mag) & (mag > 0)
    mag = np.where(usable, mag, 1.)
    u = np.where(usable, h, 0.) / mag
    x, y, z = (u[..., i:i+8] for i in (0, 9, 18))
    valid = usable[..., :8] & usable[..., 9:17] & usable[..., 18:26]
    count = np.maximum(1, valid.sum(axis=-1))
    closure = x * z * y.conj()**2
    tilt = np.log(mag[..., 18:26]) - np.log(mag[..., :8])
    values = []
    for v in (tilt, closure.real - 1, closure.imag):
        center = _median(v, valid, count)
        correction = np.where(valid, np.clip(v - center[..., None], -.15, .15), 0)
        values.append(center + correction.sum(axis=-1) / count)
    tilt_center = _median(tilt, valid, count)
    mad = _median(np.abs(tilt - tilt_center[..., None]), valid, count).mean(axis=-1)
    packets = np.stack(values, axis=-1).reshape(len(h), 32, 6)
    ok = (count >= 5).all(axis=-1)
    return np.where(ok[..., None], packets, 0.), np.where(ok, mad, 0.), ok


def track(z, valid):
    """Process in timestamp order. An invalid observation advances only the clock."""
    n = len(z)
    b = np.zeros((n, 6))
    a = np.zeros(n)
    w = np.zeros(n)
    seen = np.zeros(n, dtype=bool)
    alarms = np.zeros(n)
    peak = np.zeros(n)
    residual = np.zeros_like(z)
    for t in range(SLOTS):
        live = valid[:, t]
        x = z[:, t]
        b[live & ~seen] = x[live & ~seen]
        seen |= live
        r = np.where(live[:, None], x - b - a[:, None] * DIRECTION, 0.)
        residual[:, t] = r
        s = .5 * (r[:, 0] + r[:, 3])
        a += .125 * np.clip(s, -.25, .25)
        event = np.abs(r - s[:, None] * DIRECTION).max(axis=1) > .20
        w = np.maximum(0., w + live * np.where(event, math.log(5.), math.log(5/9)))
        peak = np.maximum(peak, w)
        alarm = w >= THRESHOLD
        alarms += alarm
        b[alarm] = x[alarm]
        a[alarm] = 0.
        w[alarm] = 0.
    return residual, alarms, peak / THRESHOLD


def features(windows):
    z, mad, valid = sanitize(windows)
    n = valid.sum(axis=1)
    denom = np.maximum(1, n)[:, None]
    r, alarms, peak = track(z, valid)
    centered = (r - r.sum(axis=1)[:, None] / denom[:, None]) * valid[..., None]
    power = np.abs(np.fft.rfft(centered, axis=1) / denom[:, None])**2
    pairs = valid[:, 1:] & valid[:, :-1]
    squared_change = np.diff(r, axis=1)**2 * pairs[..., None]
    start_n = valid[:, :8].sum(axis=1)
    end_n = valid[:, -8:].sum(axis=1)
    endpoint = (r[:, -8:].sum(axis=1) / np.maximum(1, end_n)[:, None]
                - r[:, :8].sum(axis=1) / np.maximum(1, start_n)[:, None])**2
    endpoint *= ((start_n > 0) & (end_n > 0))[:, None]
    out = np.empty((len(z), 16))
    for i, coords in enumerate(([0, 3], [1, 2, 4, 5])):
        spectral = power[:, :, coords].sum(axis=-1)
        for j, band in enumerate((slice(1, 4), slice(4, 8), slice(8, 16))):
            out[:, 3*i+j] = np.log1p(1.e5 * spectral[:, band].sum(axis=1))
        change = squared_change[:, :, coords].sum(axis=-1)
        out[:, 6+2*i] = np.log1p(1.e3 * change.sum(axis=1) / np.maximum(1, pairs.sum(axis=1)))
        out[:, 7+2*i] = np.log1p(1.e3 * change.max(axis=1))
        out[:, 10+i] = np.log1p(1.e3 * endpoint[:, coords].sum(axis=1))
    out[:, 12], out[:, 13] = alarms, peak
    out[:, 14], out[:, 15] = mad.sum(axis=1) / denom[:, 0], 1 - n / SLOTS
    return out


@dataclass
class Model:
    weights: np.ndarray
    bias: np.ndarray
    q: float
    certified: bool
    metadata: dict

    @property
    def nbytes(self):
        # Numeric parameters only; the native sizeof measurement includes ABI padding.
        return self.weights.nbytes + self.bias.nbytes + 8 + 1

    def to_dict(self):
        return dict(weights=self.weights.tolist(), bias=self.bias.tolist(),
                    q=self.q if np.isfinite(self.q) else None,
                    certified=self.certified, metadata=self.metadata)


def _scoring(model, x):
    scores = x @ model.weights.T + model.bias
    div = 1 + 4*x[:, 14] + 2*x[:, 15]
    nc = (scores.max(axis=1)[:, None] - scores) / div[:, None]
    return scores.argmax(axis=1), nc


def predict(model, x):
    raw, nc = _scoring(model, x)
    return raw, np.partition(nc, 1, axis=1)[:, 1]


def _rule(model, x):
    raw, nc = _scoring(model, x)
    members = nc <= model.q
    mask = members.astype(int) @ np.array([1, 2, 4, 8])
    eligible = (members.sum(axis=1) == 1) & (x[:, 14] <= 1.) & (x[:, 15] <= .5)
    return raw, np.partition(nc, 1, axis=1)[:, 1], mask, eligible


@lru_cache(maxsize=None)
def _upper(k, n):
    """One-sided Clopper–Pearson upper endpoint at tail probability 0.05."""
    if k == n:
        return 1.
    lo, hi = 0., 1.
    for _ in range(60):
        p = (lo + hi) / 2
        tail = sum(math.comb(n, i)*p**i*(1-p)**(n-i) for i in range(k+1))
        if tail > .05:
            lo = p
        else:
            hi = p
    return hi


def recalibrate(model, x, y, rank_n):
    """Freeze the set threshold before the independent eligible-error audit."""
    x, y = np.asarray(x), np.asarray(y)
    if len(y) != len(x) or (rank_n, len(y)) not in ((10, 24), (40, 80)):
        raise ValueError("calibration requires either 10+14 target or 40+40 source labels")
    if np.any((y < -1) | (y >= 4)):
        raise ValueError("expected known labels 0..3 or -1 for unknown")
    _, nc = _scoring(model, x[:rank_n])
    y0 = y[:rank_n]
    scores = np.where(y0 < 0, np.inf, nc[np.arange(rank_n), y0])
    # Exact integer rank avoids rounding at integral ranks.
    k = (905*(rank_n+1) + 999)//1000
    q = float(np.sort(scores)[k-1]) if k <= rank_n else np.inf
    new = replace(model, q=q)
    raw, _, _, elig = _rule(new, x[rank_n:])
    m, n = int(elig.sum()), len(elig)
    err = int(np.sum(elig & (raw != y[rank_n:])))
    lower = 1 - _upper(n-m, n)
    upper = _upper(err, m)
    bound = min(1., (lower*upper+RHO)/(lower-RHO)) if lower > RHO else 1.
    certified = bound <= RISK
    meta = dict(rank_n=rank_n, audit_n=n, rank=k, eligible_n=m, errors=err,
                q=q if np.isfinite(q) else None, acceptance_lower=lower, error_upper=upper,
                transported_error_upper=bound, certified=certified,
                queries=0 if rank_n == 40 else 24)
    return replace(new, certified=certified, metadata=meta)


def fit(train_x, y, cal_x, cal_y):
    """Affine shrinkage discriminant fitted only to labeled source training windows."""
    center = train_x.mean(axis=0)
    scale = np.maximum(train_x.std(axis=0), .02)
    z = (train_x - center) / scale
    means = np.stack([z[y == i].mean(axis=0) for i in range(4)])
    resid = z - means[y]
    cov = resid.T @ resid / (len(z) - 4)
    coef = np.linalg.solve(.85*cov + .15*np.eye(z.shape[1]), means.T).T
    weights = coef / scale
    bias = -.5 * (means*coef).sum(axis=1) - weights @ center
    return recalibrate(Model(weights, bias, np.inf, False, {}), cal_x, cal_y, 40)


def deploy(model, pilot_x, audit_callback, test_x):
    """The controller can ask for one complete audit before observing scored windows."""
    epoch = model
    if audit_callback is not None:
        audit_x, audit_y = audit_callback()
        epoch = recalibrate(model, audit_x, audit_y, 10)
    raw, confidence, mask, eligible = _rule(epoch, test_x)
    decision = np.where(eligible & epoch.certified, raw, -1)
    metadata = dict(epoch.metadata, pilot_alarms=int(np.sum(pilot_x[:, 12] > 0)))
    return dict(raw=raw, confidence=confidence, decision=decision, mask=mask,
                drift=test_x[:, 12], shift_score=test_x[:, 13],
                queries=metadata["queries"], metadata=metadata)
