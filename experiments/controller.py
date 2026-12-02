"""Frozen-centroid class and shift scores for the budgeted TT-BCC controller."""
import math

import numpy as np


ALPHA, SHIFT_ALPHA = 0.10, 0.05


def quantile(scores, alpha):
    """Split-conformal upper order statistic, extended by +infinity."""
    scores = np.asarray(scores)
    if scores.ndim != 1 or not len(scores) or not np.isfinite(scores).all() or not 0 < alpha < 1:
        raise ValueError("calibration requires finite scores and alpha in (0,1)")
    rank = math.ceil((len(scores) + 1) * (1 - alpha))
    return float("inf") if rank > len(scores) else float(np.partition(scores, rank - 1)[rank - 1])


class FrozenModel:
    def __init__(self, x, y):
        # FFT reference and native C both use binary64 feature/model coordinates.
        self.mean = np.mean(x, axis=0)
        self.scale = np.maximum(np.std(x, axis=0), 1.e-10)
        z = (x - self.mean) / self.scale
        self.centroids = np.array([z[y == k].mean(axis=0) for k in range(4)], dtype=np.float64)

    def score(self, x):
        z = (x - self.mean) / self.scale
        d = np.sum((z[:, None, :] - self.centroids)**2, axis=-1)
        raw = np.argmin(d, axis=1)
        row = np.arange(len(d))
        best = d[row, raw]
        other = d.copy()
        other[row, raw] = np.inf
        second = other.min(axis=1)
        # A non-winner's nearest alternative is the winner. The winner uses the runner-up.
        scores = d - best[:, None]
        scores[row, raw] = best - second
        return raw, second - best, best, scores

    def calibrate(self, x, y):
        if np.any((y < 0) | (y >= len(self.centroids))):
            raise ValueError("known labels required to recalibrate")
        _, _, shift, scores = self.score(x)
        return (quantile(scores[np.arange(len(y)), y], ALPHA), quantile(shift, SHIFT_ALPHA))

    def predict(self, x, qclass, qshift, lock=False):
        raw, confidence, shift, scores = self.score(x)
        allowed = scores <= qclass
        mask = allowed.astype(int) @ (1 << np.arange(allowed.shape[1]))
        decision = np.where(allowed.sum(axis=1) == 1, raw, -1)
        decision[shift > qshift] = -2
        if lock:
            decision[:] = -2
        return raw, confidence, decision, shift, mask

    def export(self, qclass, qshift, seed, names):
        return dict(seed=seed, classes=["empty", "breathing", "walking", "fall"],
                    feature_names=list(names), mean=self.mean.tolist(), scale=self.scale.tolist(),
                    centroids=self.centroids.tolist(), qclass=qclass, qshift=qshift)

    def parameter_bytes(self):
        # C firmware stores binary64 means, scales, class centroids and two thresholds.
        return self.mean.nbytes + self.scale.nbytes + self.centroids.nbytes + 16
