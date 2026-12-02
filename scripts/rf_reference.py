"""Track B independent binary64 FFT reference. Signed tone order is -26..-1, +1..+26."""
import numpy as np

N = 32
FS = 4.0
TONES = np.r_[np.arange(-26, 0), np.arange(1, 27)]
CENTERS = np.r_[np.arange(-18, -8), np.arange(9, 19)]
BINS = np.array([1, 2, 3, 5, 8, 11, 14])
GROUP_NAMES = tuple(f"power_bin_{k}" for k in BINS) + (
    "mean_increment_energy", "peak_increment_energy", "peak_energy_fraction")
FEATURE_NAMES = tuple(f"{group}_{name}" for group in ("closure", "tilt")
                      for name in GROUP_NAMES)


def packet_channels(h):
    """Four closure components and two spectral tilts, resetting holds per window."""
    h = np.asarray(h, dtype=np.complex128)
    if h.ndim < 2 or h.shape[-1] != len(TONES) or not np.isfinite(h).all():
        raise ValueError("expected finite (..., time, 52) signed-tone CSI")
    l, c, r = (h[..., np.searchsorted(TONES, CENTERS + shift)] for shift in (-8, 0, 8))
    # Scale each triple before taking fourth powers. The common positive scale cancels.
    scale = np.maximum.reduce([np.abs(l), np.abs(c), np.abs(r)])
    valid = (l != 0) & (c != 0) & (r != 0) & np.isfinite(scale)
    scale = np.where(valid, scale, 1.0)
    with np.errstate(over="ignore", invalid="ignore", divide="ignore", under="ignore"):
        a, b = (l / scale) * (r / scale), (c / scale) ** 2
        den = abs(a) ** 2 + abs(b) ** 2
        valid &= (den > 0) & np.isfinite(den)
        q = np.divide(2 * a * b.conj(), den, where=valid, out=np.zeros_like(a))
    shape = h.shape[:-1] + (2, 10)
    count = valid.reshape(shape).sum(axis=-1)
    means = q.reshape(shape).sum(axis=-1) / np.maximum(count, 1)
    halves = h.reshape(h.shape[:-1] + (2, 26))
    scale = np.maximum(np.abs(halves.real), np.abs(halves.imag)).max(axis=-1, keepdims=True)
    half_power = np.abs(halves / np.where(scale > 0, scale, 1.0)) ** 2
    lower = half_power[..., :13].sum(axis=-1)
    upper = half_power[..., 13:].sum(axis=-1)
    energy = upper + lower
    tilt = (upper - lower) / np.where(energy > 0, energy, 1.0)
    # A leading missing block has a zero initial condition.
    for t in range(1, h.shape[-2]):
        means[..., t, :] = np.where(count[..., t, :], means[..., t, :], means[..., t-1, :])
        tilt[..., t, :] = np.where(energy[..., t, :], tilt[..., t, :], tilt[..., t-1, :])
    return np.stack((means[..., 0].real, means[..., 0].imag,
                     means[..., 1].real, means[..., 1].imag,
                     tilt[..., 0], tilt[..., 1]), axis=-1)


def temporal_features(x):
    """Seven two-band complex-channel powers plus three first-difference summaries."""
    x = np.asarray(x, dtype=np.float64)
    if x.ndim < 2 or x.shape[-2] != N or x.shape[-1] not in (2, 4, 6):
        raise ValueError("expected 32 packets and 2, 4 or 6 temporal channels")
    if x.shape[-1] == 6:
        return np.concatenate((temporal_features(x[..., :4]), temporal_features(x[..., 4:])), axis=-1)
    fft = np.fft.rfft(x, axis=-2) / N
    power = np.sum(abs(fft[..., BINS, :]) ** 2, axis=-1)
    increment = np.sum(np.diff(x, axis=-2) ** 2, axis=-1)
    peak, total = np.max(increment, axis=-1), np.sum(increment, axis=-1)
    fraction = np.divide(peak, total, where=total > 1e-24, out=np.zeros_like(peak))
    return np.concatenate((power, np.stack((total / (N-1), peak, fraction), axis=-1)), axis=-1)


def features(h):
    return temporal_features(packet_channels(h))
