"""Common ShiftProof-CSI 802.11n simulator (SI units), with a Track B orientation arm.

The reference world/split seeds and draws are preserved for all canonical arms.
"""
from dataclasses import dataclass

import numpy as np

C = 299792458.0
FC = 2.437e9
TONES = np.r_[np.arange(-26, 0), np.arange(1, 27)]
OFFSET = TONES * 312500.0
FREQ = FC + OFFSET
T = np.arange(32) / 4.0
CLASSES = ("empty", "breathing", "walking", "fall")
SHIFTS = ("cross_room", "furniture", "orientation", "cross_subject", "hardware")
FAILURES = ("through_wall", "multi_person", "slow_posture")
REGIMES = ("source",) + SHIFTS + FAILURES


@dataclass
class Room:
    size: np.ndarray
    tx: np.ndarray
    rx: np.ndarray
    furniture: np.ndarray
    surface_phase: np.ndarray
    furniture_phase: np.ndarray


@dataclass(frozen=True)
class Avatar:
    torso_height_m: float
    body_scale: float
    breath_hz: float
    chest_excursion_m: float
    cadence_hz: float


def avatar_for(seed, identity):
    """Persistent source (0), held-out (1), or interfering (2) synthetic person."""
    rng = np.random.default_rng(np.random.SeedSequence([seed, 2002, identity]))
    held_out = identity == 1
    return Avatar(torso_height_m=rng.uniform(1.03, 1.19) if held_out else rng.uniform(1.19, 1.36),
                  body_scale=rng.uniform(.65, .81) if held_out else rng.uniform(.93, 1.07),
                  breath_hz=rng.uniform(.17, .22) if held_out else rng.uniform(.20, .38),
                  chest_excursion_m=rng.uniform(.006, .011),
                  cadence_hz=rng.uniform(.96, 1.26) if held_out else rng.uniform(1.32, 1.87))


def room_for(seed, regime):
    rng = np.random.default_rng(np.random.SeedSequence([seed, 1001]))
    other = regime == "cross_room"
    size = np.array([6.8, 3.7, 2.9] if other else [5.3, 4.6, 2.7])
    tx = np.array([1.7, 0.45, 1.8] if other else [0.45, 0.65, 1.4])
    rx = np.array([5.6, 3.1, 1.15] if other else [4.7, 3.5, 1.1])
    furniture = rng.uniform([0.55, 0.55, 0.45], size - [0.5, 0.5, 0.9], (6, 3))
    phase = rng.uniform(-np.pi, np.pi, 12)
    if regime == "furniture":
        furniture[:4] = rng.uniform([0.5, 0.5, 0.4], size - [0.5, 0.5, 1.0], (4, 3))
    return Room(size, tx, rx, furniture, phase[:6], phase[6:])


def steering(length):
    # Separate carrier and baseband phase to preserve the path-difference phase.
    return np.exp((-2j * np.pi / C) * length[..., None] * FREQ)


def static_channel(room, rng, n):
    images = []
    for axis in range(3):
        for wall in [0.0, room.size[axis]]:
            image = room.tx.copy()
            image[axis] = 2 * wall - image[axis]
            images.append(image)
    direct = np.linalg.norm(room.tx - room.rx)
    walls = np.linalg.norm(np.array(images) - room.rx, axis=1)
    furniture = (np.linalg.norm(room.tx - room.furniture, axis=1)
                 + np.linalg.norm(room.rx - room.furniture, axis=1))
    length = np.r_[direct, walls, furniture]
    reflection = np.r_[1., np.array([.64, .50, .59, .53, .40, .33])
                       * np.exp(1j * room.surface_phase),
                       np.linspace(.32, .14, 6) * np.exp(1j * room.furniture_phase)]
    # Small independent variation of path gain per observation, fixed in each window.
    weights = reflection / length * rng.lognormal(0., .045, (n, len(length)))
    return weights @ steering(length)


def human_channel(room, labels, regime, rng, avatar, secondary=False):
    n = len(labels)
    center = rng.uniform([.32, .28], [.67, .73], (n, 2)) * room.size[:2]
    pos = np.repeat(np.c_[center, np.full(n, avatar.torso_height_m)][:, None, :], len(T), axis=1)
    # The same person reappears across independent recordings. Orientation, effort
    # and reflective clothing can vary slightly from one recording to the next.
    mass = avatar.body_scale * rng.uniform(.975, 1.025, n)
    direction = rng.uniform(-np.pi, np.pi, n)
    if regime == "orientation":
        # Broadside motion: orthogonal to the horizontal bistatic gradient.
        # This deliberately reduces the first-order path change due to chest motion.
        tx_vec = np.c_[center - room.tx[:2], np.full(n, avatar.torso_height_m - room.tx[2])]
        rx_vec = np.c_[center - room.rx[:2], np.full(n, avatar.torso_height_m - room.rx[2])]
        grad = (tx_vec / np.linalg.norm(tx_vec, axis=1, keepdims=True)
                + rx_vec / np.linalg.norm(rx_vec, axis=1, keepdims=True))
        direction = np.arctan2(grad[:, 1], grad[:, 0]) + np.pi / 2 + .06 * direction
    unit = np.stack([np.cos(direction), np.sin(direction)], axis=1)
    phase = rng.uniform(-np.pi, np.pi, (n, 1))
    rate = np.clip(avatar.breath_hz + rng.uniform(-.027, .027, (n, 1)), .15, .40)
    breath = avatar.chest_excursion_m * rng.uniform(.8, 1.2, (n, 1)) * mass[:, None]
    chest = breath * np.sin(2 * np.pi * rate * T + phase)
    pos[:, :, :2] += chest[..., None] * unit[:, None]
    walk = labels == 2
    cadence = avatar.cadence_hz + rng.uniform(-.07, .07, (n, 1))
    distance = .68 * np.sin(2 * np.pi * rng.uniform(.12, .25, (n, 1)) * T + phase)
    pos[walk, :, :2] += distance[walk, :, None] * unit[walk, None]
    pos[walk, :, 2] += (.055 * np.sin(2 * np.pi * cadence * T + phase))[walk]
    fall = labels == 3
    t0 = rng.uniform(1.3, 6.0, (n, 1))
    width = rng.uniform(.08, .19, (n, 1))
    step = .5 * (1. + np.tanh((T - t0) / width))
    ring_time = np.maximum(T - t0, 0.)
    pos[fall, :, 2] -= ((.91 * mass[:, None] * step)
                         - .065 * np.exp(-ring_time / .50) * np.sin(2*np.pi*1.8*ring_time))[fall]
    pos[fall, :, :2] += .54 * step[fall, :, None] * unit[fall, None]
    if regime == "slow_posture":
        duration = rng.uniform(9., 20., (n, 1))
        # Smooth monotone lean / lowering with random observed segment, no impact.
        fraction = np.clip((T + rng.uniform(-1., 6., (n, 1))) / duration, 0., 1.)
        smooth = fraction ** 2 * (3 - 2 * fraction)
        pos[:, :, 2] -= .44 * smooth
        pos[:, :, :2] += .34 * smooth[..., None] * unit[:, None]
    d1 = np.linalg.norm(pos - room.tx, axis=2)
    d2 = np.linalg.norm(pos - room.rx, axis=2)
    # Bistatic single-bounce spreading; carrier phase follows ellipsoidal Fresnel zones.
    coefficient = (rng.uniform(.52, .85, n) * mass
                   * np.exp(1j * rng.uniform(-np.pi, np.pi, n)))
    if secondary:
        coefficient *= 1.65
    gain = coefficient[:, None] / (d1 * d2) ** .70
    h = gain[..., None] * steering(d1 + d2)
    h[labels == 0] = 0.
    return h


def simulate(seed, regime, labels, stream):
    """Distinct split keys ensure disjoint draws; each return is (window,packet,tone)."""
    labels = np.asarray(labels)
    n = len(labels)
    # Matching random draws across related shifts isolate the changed physical factor.
    rng = np.random.default_rng(np.random.SeedSequence([seed, stream, 211]))
    room = room_for(seed, regime)
    avatar = avatar_for(seed, 1 if regime == "cross_subject" else 0)
    h = static_channel(room, rng, n)[:, None, :] + human_channel(room, labels, regime, rng, avatar)
    if regime == "multi_person":
        other = rng.integers(1, 4, n)
        h += human_channel(room, other, regime, rng, avatar_for(seed, 2), secondary=True)
    hard = regime == "hardware"
    through = regime == "through_wall"
    snr = rng.uniform(*((-9., -2.) if through else (8., 19.) if hard else (32., 43.)), (n, 1, 1))
    if through:
        h *= .16  # penetration loss; SNR below includes this attenuation
    noise_rms = np.sqrt(np.mean(abs(h)**2, axis=(1, 2), keepdims=True) / 10**(snr / 10))
    h += noise_rms / np.sqrt(2.) * (rng.normal(size=h.shape) + 1j*rng.normal(size=h.shape))
    # Residual CFO is integrated over packet timestamps. Unrelated RPO is drawn anew per packet.
    rpo = rng.uniform(-np.pi, np.pi, (n, len(T)))
    residual_hz = rng.normal(0., 4.5 if hard else 1.1, (n, 1))
    drift = np.cumsum(rng.normal(0., .55 if hard else .09, (n, len(T))), axis=1)
    cfo_phase = 2*np.pi*np.cumsum(residual_hz + drift, axis=1) / 4.
    # SFO/timing offsets induce a linear subcarrier-phase ramp at each packet.
    tau = (rng.uniform(-22., 22., (n, 1)) + np.cumsum(
        rng.normal(0., 4.0 if hard else 0.65, (n, len(T))), axis=1)) * 1.e-9
    h *= np.exp(1j*((rpo + cfo_phase)[..., None] - 2*np.pi*tau[..., None]*OFFSET))
    packet_level = 10*np.log10(np.mean(abs(h)**2, axis=2) + 1.e-18)
    gain_db = np.clip(3 * np.rint((-9 - packet_level + rng.normal(
        0., 2.6 if hard else .55, packet_level.shape)) / 3), -12, 30)
    h *= (10**(gain_db/20))[..., None]
    drop = rng.random((n, len(T))) < (.14 if hard else .12 if through else .018)
    h[drop] = 0.
    return h.astype(np.complex64)


def labels_for(seed, stream, regime, per_class=None, count=None):
    """Scored windows balanced for precision; iid pilot/audit class draws for calibration."""
    known = np.array([1, 2, 3] if regime == "multi_person" else [0, 1, 2, 3])
    rng = np.random.default_rng(np.random.SeedSequence([seed, stream, 991]))
    if regime == "slow_posture":
        return np.full(count if count is not None else 4*per_class, -1, dtype=int)
    if per_class is None:
        return rng.choice(known, count)
    return rng.permutation(np.repeat(known, per_class))
