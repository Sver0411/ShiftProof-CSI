"""Seeded room, body, device and episode generator for the final integer-packet replay.

Each 512 s session concatenates 64 staged clips at 4 Hz. Their backgrounds and
device persist. A new body pose and starting location are drawn per clip. This is
an episode schedule, not a continuous day of human movement.
"""
from dataclasses import dataclass

import numpy as np

from experiments.simulator import Room, avatar_for, static_channel, steering, OFFSET, T

FIT = tuple(range(22000, 22016))
CAL = tuple(range(23000, 23012))
DEV = tuple(range(24000, 24012))
SEALED = tuple(range(25000, 25024))
PRIMARY = ("cross_room", "care_events")
ARMS = PRIMARY + ("low_prior", "slow_posture", "through_wall", "two_movers", "tangent",
                  "altered_reflector", "time_reversed", "abrupt_room", "gradual_drift", "snr_0", "snr_10",
                  "dropout", "tone_outliers", "packet_impulse", "snr_ramp", "combined")
KINDS = ("empty", "breathing", "walking", "fall", "slow_lower", "walking_stop", "furniture_bump")
TRUTH = np.array([0, 1, 2, 3, -1, -1, -1])
CAPS = (0, 1, 2, 4, 8, 24)
DELAY = 3
HORIZON = 64


def geometry(seed):
    rng = np.random.default_rng([seed, 101])
    size = rng.uniform([4.3, 3.2, 2.4], [8.2, 6.6, 3.3])
    tx = rng.uniform([.05, .09, .28], [.38, .55, .79]) * size
    rx = rng.uniform([.61, .46, .23], [.95, .92, .74]) * size
    furniture = rng.uniform([.35, .35, .35], size - [.35, .35, .65], (6, 3))
    phase = rng.uniform(-np.pi, np.pi, 12)
    return Room(size, tx, rx, furniture, phase[:6], phase[6:])


@dataclass
class Recording:
    h: np.ndarray
    y: np.ndarray
    kinds: np.ndarray
    onset: np.ndarray


def composition(seed, arm):
    rng = np.random.default_rng([seed, 125])
    if arm in ("care_events", "time_reversed", "fit", "cal", "noise"):
        return rng.permutation(np.repeat(np.arange(7), (10, 10, 10, 16, 6, 6, 6)))
    if arm == "low_prior":
        # Explicit scenario assumption; field prevalence is unknown. Include empty time.
        return rng.choice(7, HORIZON, p=[.30, .399, .20, .001, .04, .04, .02])
    if arm == "slow_posture":
        return np.full(HORIZON, 4)
    return rng.permutation(np.repeat(np.arange(4), 16))


def body(room, seed, kinds, tangent, secondary=False):
    rng = np.random.default_rng([seed, 144, int(secondary)])
    n = len(kinds)
    person = avatar_for(seed, 2 if secondary else 0)
    xy = rng.uniform([.25, .27], [.72, .74], (n, 2)) * room.size[:2]
    # Consecutive quiet breathing clips share pose and oscillator phase, giving
    # the long channel a genuine 16 s observation when the activity persists.
    for j in range(1, n):
        if kinds[j] == kinds[j-1] == 1:
            xy[j] = xy[j-1]
    initial = np.c_[xy, np.full(n, person.torso_height_m)]
    pos = np.tile(initial[:, None, :], (1, len(T), 1))
    direction = rng.uniform(-np.pi, np.pi, n)
    if tangent:
        a, b = initial - room.tx, initial - room.rx
        grad = a / np.linalg.norm(a, axis=1)[:, None] + b / np.linalg.norm(b, axis=1)[:, None]
        direction = np.arctan2(grad[:, 1], grad[:, 0]) + np.pi/2
    unit = np.stack((np.cos(direction), np.sin(direction)), axis=1)[:, None, :]
    phase = rng.uniform(-np.pi, np.pi, (n, 1))
    for j in range(1, n):
        if kinds[j] == kinds[j-1] == 1:
            unit[j] = unit[j-1]
            phase[j] = phase[j-1] + 2*np.pi*person.breath_hz*8
    onset = rng.uniform(.25, 7.45, (n, 1))
    elapsed = T - onset
    breath = person.chest_excursion_m * np.sin(2*np.pi*person.breath_hz*T + phase)
    pos[:, :, :2] += breath[..., None] * unit
    walk = (kinds == 2) | (kinds == 5)
    walking_clock = np.where((kinds == 5)[:, None], np.minimum(T, onset), T)
    excursion = .58*np.sin(2*np.pi*rng.uniform(.12, .26, (n, 1))*walking_clock + phase)
    pos[walk, :, :2] += (excursion[..., None]*unit)[walk]
    pos[walk, :, 2] += (.05*np.sin(2*np.pi*person.cadence_hz*walking_clock + phase))[walk]
    falling = (kinds == 3)[:, None]
    lowering = (kinds == 4)[:, None]
    drop = .5*(1 + np.tanh(elapsed/rng.uniform(.08, .25, (n, 1))))
    slow = np.clip((elapsed + 2)/rng.uniform(3, 12, (n, 1)), 0, 1)
    slow = slow**2 * (3 - 2*slow)
    after = np.maximum(elapsed, 0)
    settle = .06*np.exp(-after/.5)*np.sin(2*np.pi*1.8*after)
    pos[:, :, 2] -= (falling*(.89*drop-settle) + lowering*.60*slow)*person.body_scale
    pos[:, :, :2] += (falling*.52*drop + lowering*.27*slow)[..., None]*unit
    # A displaced furniture reflector is a separate unknown, without a human path.
    bump = kinds == 6
    pos[bump] = initial[bump, None, :]
    pos[bump, :, :2] += (.09*np.exp(-after/.28)*np.sin(2*np.pi*1.6*after))[bump, :, None]*unit[bump]
    d1, d2 = (np.linalg.norm(pos - endpoint, axis=2) for endpoint in (room.tx, room.rx))
    strength = rng.uniform(.52, .85, n)*person.body_scale*np.exp(1j*phase[:, 0])
    for j in range(1, n):
        if kinds[j] == kinds[j-1] == 1:
            strength[j] = strength[j-1]
    path = strength[:, None, None]*steering(d1+d2)/(d1*d2)[..., None]**.70
    path[kinds == 0] = 0
    return path, onset[:, 0]


def recording(seed, arm):
    if arm not in ARMS + ("fit", "noise", "cal"):
        raise ValueError(arm)
    kinds = composition(seed, arm)
    room = geometry(seed)
    rng = np.random.default_rng([seed, 155])
    base = static_channel(room, rng, len(kinds))
    h, onset = body(room, seed, kinds, arm == "tangent")
    if arm == "two_movers":
        other, _ = body(room, seed, rng.integers(1, 4, HORIZON), False, True)
        h += 1.65*other
    if arm in ("altered_reflector", "gradual_drift"):
        moved = geometry(seed)
        moved.furniture[0] += [.43, -.38, .12]
        # Identical gain realizations isolate a reflector displacement.
        altered = static_channel(moved, np.random.default_rng([seed, 155]), HORIZON)
        fraction = np.linspace(0, 1, HORIZON) if arm == "gradual_drift" else np.ones(HORIZON)
        base += fraction[:, None]*(altered-base)
    h += base[:, None, :]
    if arm == "abrupt_room":
        switch = int(rng.integers(17, 47))
        moved = geometry(seed + 100000)
        new_path, _ = body(moved, seed, kinds, False)
        h[switch:] = (static_channel(moved, rng, HORIZON)[:, None, :] + new_path)[switch:]
    # Randomized device floor/day gain, LO/timing and quantizer are independent of labels.
    device = np.random.default_rng([seed, 189])
    snr = rng.uniform(32, 43, HORIZON) + device.uniform(-2, 2)
    if arm in ("snr_0", "combined"):
        snr[:] = 0
    if arm == "snr_10":
        snr[:] = 10
    if arm == "through_wall":
        h *= .16
        snr = rng.uniform(-9, -2, HORIZON)
    if arm == "snr_ramp":
        snr = np.linspace(20, 0, HORIZON)
    if arm == "noise":
        snr = rng.uniform(-2, 32, HORIZON)
    rms = np.sqrt(np.mean(abs(h)**2, axis=(1, 2)) / (2*10**(snr/10)))
    h += (rng.normal(size=h.shape) + 1j*rng.normal(size=h.shape))*rms[:, None, None]
    phase = rng.uniform(-np.pi, np.pi, (HORIZON, 32, 1))
    slope = rng.normal(0, 12e-9, (HORIZON, 32, 1))
    h *= np.exp(1j*(phase+2*np.pi*slope*OFFSET))
    power = np.maximum(np.sqrt(np.mean(abs(h)**2, axis=2, keepdims=True)), 1e-9)
    # Quantized half-octave AGC.
    h *= 2**(.5*np.rint(2*np.log2(device.uniform(35, 50)/power)))
    imp = rng.random((HORIZON, 32)) < .045
    tone = rng.random(h.shape) < .045
    replacements = rng.integers(-127, 128, h.shape) + 1j*rng.integers(-127, 128, h.shape)
    if arm in ("packet_impulse", "noise", "combined"):
        h[imp] = replacements[imp]
    if arm in ("tone_outliers", "noise", "combined"):
        h[tone] = replacements[tone]
    drop = rng.random((HORIZON, 32)) < (.20 if arm in ("dropout", "combined", "noise") else .018)
    if arm == "combined":
        start = rng.integers(1, 27, HORIZON)
        drop |= (np.arange(32) >= start[:, None]) & (np.arange(32) < start[:, None]+4)
    h[drop] = 0
    quant = lambda x: np.clip(np.rint(x), -128, 127).astype(np.float32)
    iq = (quant(h.real) + 1j*quant(h.imag)).astype(np.complex64)
    if arm == 'time_reversed':
        iq = iq[:, ::-1].copy()
        onset = T[-1]-onset  # mirror the synthetic trajectory clock for this surrogate
    return Recording(iq, TRUTH[kinds], kinds, np.where(kinds == 3, onset, np.nan))
