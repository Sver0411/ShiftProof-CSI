"""Host training, ctypes deployment API, and independent scalar float32 DSP oracle.

Use native_features on (N,T,52) equally spaced ordered complex frames. fit_model
uses disjoint training and labeled calibration arrays. native_predict mutates a
model only when adaptation is enabled. Copy with Model.from_buffer_copy(model).
"""
from __future__ import annotations

import ctypes as ct
import ctypes.util
from functools import lru_cache
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

import numpy as np

ROOT = Path(__file__).resolve().parent
FEATURE_DIM = 12
F = np.float32
Float = ct.c_float
Vector4 = Float * 4
Vector8 = Float * 8
FloatPtr = ct.POINTER(Float)
IntPtr = ct.POINTER(ct.c_int32)
CFLAGS = ["-std=c11", "-O3", "-ffp-contract=off", "-Wall", "-Wextra", "-Werror"]


class Model(ct.Structure):
    _fields_ = [("centers", Vector8 * 4), ("reference", Vector8 * 4),
                ("scale", Vector8), ("location", Vector4), ("spread", Vector4),
                ("basis", Vector4 * 2), ("q", Float), ("shift_q", Float),
                ("spent", ct.c_uint32), ("unknown_lock",ct.c_int32)]


class Result(ct.Structure):
    _fields_ = [("scores", Vector4), ("score", Float), ("shift_score", Float),
                ("drift", Float), ("live_q", Float), ("raw", ct.c_int32),
                ("decision", ct.c_int32), ("set_mask", ct.c_int32)]


_BUILD_DIR = None


@lru_cache(maxsize=None)
def load_native(library=None):
    global _BUILD_DIR
    if library is None:
        _BUILD_DIR = tempfile.TemporaryDirectory(prefix="shiftproof-kernel-")
        library = Path(_BUILD_DIR.name) / ("libsp.dylib" if sys.platform == "darwin" else "libsp.so")
        subprocess.run(shlex.split(os.environ.get("CC", "cc")) + CFLAGS + [
            "-fPIC", "-shared", str(ROOT / "native/shiftproof.c"),
            "-lm", "-o", str(library)
        ], check=True)
    lib = ct.CDLL(str(library))
    lib.sp_window.argtypes = [FloatPtr, ct.c_uint, FloatPtr]
    lib.sp_sanitize.argtypes = [FloatPtr, FloatPtr, FloatPtr, ct.POINTER(ct.c_uint8)]
    lib.sp_predict.argtypes = [ct.POINTER(Model), FloatPtr, Float, ct.POINTER(Result)]
    lib.sp_predict.restype = None
    lib.sp_recalibrate.argtypes = [ct.POINTER(Model), FloatPtr, IntPtr, ct.c_size_t,
                                   ct.c_uint32, Float, Float]
    return lib


def fp(array):
    return array.ctypes.data_as(FloatPtr)


def native_features(windows, library=None):
    frames = np.ascontiguousarray(windows, dtype=np.complex64)
    if frames.ndim != 3 or frames.shape[2] != 52 or frames.shape[1] not in (8, 16, 32):
        raise ValueError("expected N windows of 8, 16 or 32 time slots with 52 tones")
    out = np.empty((len(frames), FEATURE_DIM), dtype=np.float32)
    kernel = load_native(library)
    for frame, row in zip(frames, out):
        if kernel.sp_window(fp(frame), len(frame), fp(row)) != 1:
            raise RuntimeError("kernel rejected window")
    return out


def _features(x):
    a = np.ascontiguousarray(x, dtype=np.float32)
    if a.ndim != 2 or a.shape[1] != FEATURE_DIM or not np.all(np.isfinite(a)):
        raise ValueError("expected finite (N,12) feature matrix")
    return a


def _labels(y, n, allow_unknown=False):
    raw = np.asarray(y)
    if raw.shape != (n,) or raw.dtype.kind not in "iu" or np.any(raw < (-1 if allow_unknown else 0)) or np.any(raw >= 4):
        raise ValueError("invalid label array")
    return np.ascontiguousarray(raw, dtype=np.int32)


def quantile(scores, alpha):
    if not 0 < F(alpha) < 1 or len(scores) == 0:
        raise ValueError("need a nonempty calibration set and alpha in (0,1)")
    rank = len(scores) + 1 - int((len(scores) + 1) * float(F(alpha)))
    return float("inf") if rank > len(scores) else float(np.partition(scores, rank - 1)[rank - 1])


def fit_model(train_x, train_y, cal_x, cal_y, alpha=.1, shift_alpha=.05):
    train, cal = _features(train_x), _features(cal_x)
    y, cy = _labels(train_y, len(train)), _labels(cal_y, len(cal))
    if len(np.unique(y)) != 4:
        raise ValueError("all four source classes must occur in training")
    m = Model()
    dynamic = train[:, :8].astype(float)
    for k in range(4):
        m.centers[k][:] = dynamic[y == k].mean(axis=0)
        m.reference[k][:] = m.centers[k][:]
    m.scale[:] = np.maximum(dynamic.std(axis=0), 1e-4)
    static = train[:, 8:].astype(float)
    m.location[:] = static.mean(axis=0)
    m.spread[:] = np.maximum(static.std(axis=0), 1e-4)
    standardized = (static - m.location[:]) / m.spread[:]
    _, _, vt = np.linalg.svd(standardized, full_matrices=False)
    for k in range(2):
        m.basis[k][:] = vt[k]
    scores = native_predict(cal, m)
    m.q = quantile(scores["scores"][np.arange(len(cal)), cy], alpha)
    m.shift_q = quantile(scores["shift_score"], shift_alpha)
    return m


def native_predict(x, model, adapt_rate=0.0, library=None):
    a = _features(x)
    if not np.isfinite(adapt_rate) or not 0 <= adapt_rate <= 1:
        raise ValueError("adapt_rate must lie in [0,1]")
    results = (Result * len(a))()
    kernel = load_native(library)
    for i, row in enumerate(a):
        kernel.sp_predict(ct.byref(model), fp(row), adapt_rate, ct.byref(results[i]))
    return {name: np.asarray([list(getattr(r, name)) if name == "scores" else getattr(r, name)
                              for r in results], dtype=np.int32 if typ is ct.c_int32 else np.float32)
                      .reshape((len(a), 4) if name == "scores" else (len(a),))
            for name, typ in Result._fields_}


def native_recalibrate(model, audit_x, audit_y, budget, alpha=.1, shift_alpha=.05, library=None):
    a = _features(audit_x)
    y = _labels(audit_y, len(a), allow_unknown=True)
    if not isinstance(budget, (int, np.integer)) or not 0 <= budget <= 2**32 - 1:
        raise ValueError("invalid label budget")
    used = load_native(library).sp_recalibrate(ct.byref(model), fp(a), y.ctypes.data_as(IntPtr),
                                               len(a), int(budget), alpha, shift_alpha)
    if used < 0:
        raise ValueError("audit rejected: invalid quantile, empty/oversized block, or insufficient remaining budget")
    return used


