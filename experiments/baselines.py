"""Comparators based on the common ShiftProof-CSI benchmark.

The self-training comparator uses the same closure and tilt coordinates as TT-BCC. All learner
hyperparameters are fixed across conditions and seeds.
"""
import numpy as np


def fill_packets(windows):
    # All methods see the same complete observation window. Causal hold tolerates erasures.
    x = np.asarray(windows)
    keep = np.any(x != 0, axis=2)
    indices = np.maximum.accumulate(np.where(keep, np.arange(x.shape[1]), -1), axis=1)
    held = x[np.arange(len(x))[:, None], np.maximum(indices, 0)]
    held[indices < 0] = 0.
    return held


def amplitude(windows):
    return abs(fill_packets(windows)).reshape(len(windows), -1).astype(np.float64)


def phase(windows):
    # Retain common phase and timing slope in this deliberately unsanitized comparator.
    angles = np.angle(fill_packets(windows))
    return np.unwrap(np.unwrap(angles, axis=-1), axis=1).reshape(len(windows), -1).astype(np.float64)


def spectrogram(windows):
    x = abs(fill_packets(windows))
    # Average adjacent physical tones in four bands. Hann STFT, 16 packets, hop 4.
    x = x.reshape(len(x), 32, 4, 13).mean(axis=-1)
    frames = np.lib.stride_tricks.sliding_window_view(x, 16, axis=1)[:, ::4]
    spec = abs(np.fft.rfft((frames - frames.mean(axis=-1, keepdims=True)) *
                           np.hanning(16), axis=-1)) ** 2
    return np.log1p(10 * spec).reshape(len(x), -1).astype(np.float64)


def temporal_summary(x):
    seq = x.reshape(len(x), 32, 52)
    changes = np.abs(np.diff(seq, axis=1))
    return np.concatenate([seq.mean(axis=1), seq.std(axis=1), changes.mean(axis=1),
                           changes.max(axis=1), np.quantile(changes, .85, axis=1)], axis=1)


def centroid_scores(x, centers):
    return -(np.mean(x*x, axis=1, keepdims=True)
             + np.mean(centers*centers, axis=1) - 2*(x @ centers.T) / x.shape[1])


def labels_and_gap(scores):
    order = np.argsort(scores, axis=1)
    row = np.arange(len(scores))
    return order[:, -1], scores[row, order[:, -1]] - scores[row, order[:, -2]]


class Baseline:
    def __init__(self, method, windows, y, seed):
        self.method = method
        self.transform = {"raw_amplitude": amplitude, "unwrapped_phase": phase,
                          "pca_linear": amplitude, "spectrogram_mlp": spectrogram}[method]
        x = self.transform(windows)
        if method in ("raw_amplitude", "unwrapped_phase"):
            x = temporal_summary(x)
        self.mean = x.mean(axis=0)
        self.std = np.maximum(x.std(axis=0), 1.e-6)
        z = (x - self.mean) / self.std
        targets = np.eye(4)[y]
        if method in ("raw_amplitude", "unwrapped_phase"):
            self.prior = targets.mean(axis=0)
            self.ridge = z.T @ np.linalg.solve(z @ z.T + len(z)*.5*np.eye(len(z)),
                                                targets - self.prior)
            return
        if method == "pca_linear":
            # Dual PCA avoids a full 1664 x 1664 covariance factorization.
            eigen, vec = np.linalg.eigh(z @ z.T)
            self.projection = (z.T @ vec[:, -12:]) / np.sqrt(np.maximum(eigen[-12:], 1.e-10))
            pcs = z @ self.projection
            self.prior = targets.mean(axis=0)
            self.ridge = np.linalg.solve(pcs.T @ pcs + np.eye(12), pcs.T @ (targets - self.prior))
            return
        rng = np.random.default_rng(np.random.SeedSequence([seed, 29]))
        self.w1 = rng.normal(0, np.sqrt(2./z.shape[1]), (z.shape[1], 24))
        self.b1 = np.zeros(24)
        self.w2 = rng.normal(0, 1/np.sqrt(24), (24, 4))
        self.b2 = np.zeros(4)
        # Train both layers by full-batch cross-entropy, Adam, fixed 100 updates.
        params = [self.w1, self.b1, self.w2, self.b2]
        moments = [np.zeros_like(p) for p in params]
        seconds = [np.zeros_like(p) for p in params]
        for step in range(1, 101):
            hidden = np.maximum(z @ self.w1 + self.b1, 0.)
            logits = hidden @ self.w2 + self.b2
            prob = np.exp(logits - logits.max(axis=1, keepdims=True))
            err = (prob / prob.sum(axis=1, keepdims=True) - targets) / len(z)
            dz = (err @ self.w2.T) * (hidden > 0)
            grads = [z.T @ dz + .001*self.w1, dz.sum(axis=0),
                     hidden.T @ err + .001*self.w2, err.sum(axis=0)]
            for param, grad, m, v in zip(params, grads, moments, seconds):
                m *= .9
                m += .1*grad
                v *= .999
                v += .001*grad*grad
                param -= .007*(m/(1 - .9**step))/(np.sqrt(v/(1 - .999**step)) + 1.e-8)

    def predict(self, windows):
        x = self.transform(windows)
        if self.method in ("raw_amplitude", "unwrapped_phase"):
            scores = ((temporal_summary(x)-self.mean)/self.std) @ self.ridge + self.prior
        elif self.method == "pca_linear":
            scores = ((x - self.mean)/self.std @ self.projection) @ self.ridge + self.prior
        else:
            hidden = np.maximum((x - self.mean)/self.std @ self.w1 + self.b1, 0.)
            scores = hidden @ self.w2 + self.b2
        return labels_and_gap(scores)

    def parameter_bytes(self):
        return sum(a.nbytes for a in vars(self).values() if isinstance(a, np.ndarray))


class SelfTrainer:
    """Confidence-filtered test-time centroid self-training, with no abstention."""
    def __init__(self, x, y):
        self.scale = np.maximum(np.std(x, axis=0), 1.e-10)
        z = x / self.scale
        self.centers = np.array([z[y == i].mean(axis=0) for i in range(4)])
        _, gaps = labels_and_gap(centroid_scores(z, self.centers))
        self.threshold = np.quantile(gaps, .30)
        self.initial = self.centers.copy()

    def predict(self, features):
        guesses, confidence, displacement = [], [], []
        for row in features / self.scale:
            scores = -np.mean((self.centers - row)**2, axis=1)
            order = np.argsort(scores)
            guess = order[-1]
            gap = scores[guess] - scores[order[-2]]
            if gap >= self.threshold:
                self.centers[guess] += .08 * (row - self.centers[guess])
            guesses.append(guess)
            confidence.append(gap)
            displacement.append(np.sqrt(np.mean((self.centers - self.initial)**2, axis=1)).max())
        return np.array(guesses), np.array(confidence), np.array(displacement)

    def parameter_bytes(self):
        return self.scale.nbytes + self.centers.nbytes + 8
