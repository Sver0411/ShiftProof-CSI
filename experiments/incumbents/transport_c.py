"""Causal diagonal transport and delayed verification for four activity classes."""
from dataclasses import dataclass
from math import ceil

import numpy as np


DIM, CLASSES, CELLS = 20, 4, 16
ETA, BLEND = 1 / 32, 0.5
ALPHA, SHIFT_ALPHA = 0.10, 0.05
UNSEEN, PENDING, VALID, BAD = range(4)


def upper_rank(scores, alpha):
    """Upper split-conformal quantile with an extra atom at infinity."""
    rank = ceil((len(scores) + 1) * (1 - alpha))
    if rank > len(scores):
        return float("inf")
    return float(np.partition(scores, rank - 1)[rank - 1])


def log_features(x):
    x = np.asarray(x, dtype=np.float64)
    if x.ndim not in (1, 2) or x.shape[-1] != DIM or not np.all(np.isfinite(x)) or np.any(x < 0):
        raise ValueError("expected finite nonnegative 20-dimensional features")
    return np.log(np.maximum(x, 1e-12))


def labels(y, n, require_all=False):
    y = np.asarray(y)
    if (y.shape != (n,) or y.dtype.kind not in "iu" or n == 0 or
            np.any(y < 0) or np.any(y >= CLASSES) or (require_all and len(set(y)) != CLASSES)):
        raise ValueError("expected known class labels for each source feature vector")
    return y


def margins(d):
    raw = np.argmin(d, axis=-1)
    nearest = np.min(d, axis=-1)
    second = np.partition(d, 1, axis=-1)[..., 1]
    return raw, d - np.where(np.arange(CLASSES) == np.expand_dims(raw, -1),
                             np.expand_dims(second, -1), np.expand_dims(nearest, -1))


@dataclass
class Source:
    mean: np.ndarray
    scale: np.ndarray
    center: np.ndarray
    var: np.ndarray
    axis: np.ndarray
    qclass: float = 0.0
    qshift: float = 0.0
    trusted: int = 0

    def standardize(self, x):
        return (log_features(x) - self.mean) / self.scale

    def distances(self, z):
        return np.sum((z[..., None, :] - self.center) ** 2 / self.var, axis=-1)

    def residual(self, z):
        return np.sqrt(np.maximum(0, np.sum(z * z, axis=-1) - (z @ self.axis) ** 2) / DIM)

    def score(self, x):
        raw, scores = margins(self.distances(self.standardize(x)))
        return raw, -np.min(scores, axis=-1)

    def frozen_parameter_bytes(self):
        return sum(a.nbytes for a in (self.mean, self.scale, self.center, self.var))

    def parameter_bytes(self):
        # Scalar payload. Actual aligned struct sizeof is measured by the C harness.
        return self.frozen_parameter_bytes() + self.axis.nbytes + 2 * 8 + 4

    def export(self):
        return {k: v.tolist() if isinstance(v, np.ndarray) else v for k, v in vars(self).items()}


def fit_source(x, y, cal_x, cal_y):
    f = log_features(x)
    if f.ndim != 2:
        raise ValueError("source fitting needs a feature matrix")
    y = labels(y, len(f), require_all=True)
    mean, scale = np.mean(f, axis=0), np.maximum(np.std(f, axis=0), .05)
    z = (f - mean) / scale
    center = np.vstack([z[y == c].mean(axis=0) for c in range(CLASSES)])
    var = np.maximum(np.mean((z - center[y]) ** 2, axis=0), .10)
    axis = np.linalg.svd(z, full_matrices=False)[2][0]
    source = Source(mean, scale, center, var, axis)
    zc = source.standardize(cal_x)
    if zc.ndim != 2:
        raise ValueError("calibration needs a feature matrix")
    cy = labels(cal_y, len(zc))
    raw, scores = margins(source.distances(zc))
    shift = source.residual(zc)
    source.qclass = upper_rank(scores[np.arange(len(cy)), cy], ALPHA)
    source.qshift = upper_rank(shift, SHIFT_ALPHA)
    easy = (np.sum(scores <= source.qclass, axis=1) == 1) & (shift <= source.qshift)
    for c in range(CLASSES):
        in_cell = easy & (raw == c)
        if in_cell.any() and np.all(cy[in_cell] == c):
            source.trusted |= 1 << c
    return source


class Gate:
    """Cache one witness per cell. Risk credits are debited before public release."""
    def __init__(self, trusted, budget=24, policy="active", horizon=64):
        if not isinstance(budget, (int, np.integer)) or not 0 <= budget <= 24:
            raise ValueError("query cap must lie in [0,24]")
        if policy not in ("active", "uniform") or horizon < 1:
            raise ValueError("invalid query policy or horizon")
        self.status = [VALID if trusted & (1 << c) else UNSEEN for c in range(CELLS)]
        self.budget, self.policy = budget, policy
        count = min(budget, horizon)
        self.schedule = {j * horizon // count for j in range(count)} if policy == "uniform" else set()
        self.spent = self.accepted = self.risk_used = 0
        self.pending = {}
        self.last = -1

    def decide(self, window_id, raw, mask, shifted):
        if not isinstance(window_id, (int, np.integer)) or not self.last < window_id <= 0xffffffff:
            raise ValueError("window IDs must be strictly increasing uint32 values")
        self.last = window_id
        singleton = mask != 0 and (mask & (mask - 1)) == 0
        cell = int(raw + 4 * (int(not singleton) + 2 * int(shifted)))
        before = self.status[cell]
        trigger = before == UNSEEN if self.policy == "active" else window_id in self.schedule
        query = bool(self.spent < self.budget and trigger)
        if query:
            self.spent += 1
            self.pending[window_id] = cell
            if before == UNSEEN:
                self.status[cell] = PENDING
        provisional = before in (UNSEEN, PENDING) and 10 * (self.risk_used + 1) <= self.accepted + 1
        release = before == VALID or provisional
        self.risk_used += int(provisional)
        self.accepted += int(release)
        return dict(raw=int(raw), decision=int(raw if release else (-2 if shifted else -1)),
                    query=query, queries=self.spent, cell=cell, status_before=before,
                    provisional=bool(provisional), set_mask=int(mask))

    def feedback(self, window_id, truth):
        if window_id not in self.pending or not isinstance(truth, (int, np.integer)) or not -1 <= truth < CLASSES:
            raise ValueError("invalid or unsolicited verification response")
        cell = self.pending.pop(window_id)
        if self.status[cell] == PENDING:
            self.status[cell] = VALID if truth == cell % CLASSES else BAD


class Session:
    def __init__(self, source, budget=24, adapt=True, policy="active", horizon=64):
        self.source, self.adapt = source, adapt
        self.mu, self.second = np.zeros(DIM), np.ones(DIM)
        self.gate = Gate(source.trusted, budget, policy, horizon)

    def _update(self, z):
        if self.adapt:
            obs = np.clip(z, -6, 6)
            self.mu = (1 - ETA) * self.mu + ETA * obs
            self.second = (1 - ETA) * self.second + ETA * obs ** 2

    def warm(self, x):
        for z in np.atleast_2d(self.source.standardize(x)):
            self._update(z)

    def step(self, window_id, feature):
        z = self.source.standardize(feature)
        if z.ndim != 1:
            raise ValueError("step needs one feature vector")
        sd = np.sqrt(np.clip(self.second - self.mu ** 2, .25, 4.0))
        a = BLEND * self.mu
        b = 1 + BLEND * (sd - 1)
        d = self.source.distances((z - a) / b)
        raw, scores = margins(d)
        residual = float(self.source.residual(z))
        mask = int(np.dot((scores <= self.source.qclass), [1, 2, 4, 8]))
        drift = float(np.max(np.linalg.norm(a + (b - 1) * self.source.center, axis=1)))
        out = self.gate.decide(window_id, int(raw), mask, residual > self.source.qshift)
        self._update(z)
        return dict(**out, confidence=float(-scores[raw]), shift_score=residual,
                    live_q=self.source.qclass, drift=drift)

    def feedback(self, window_id, truth):
        self.gate.feedback(window_id, truth)
