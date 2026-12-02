"""Python bindings for the canonical C11 arithmetic kernel shared with ESP-IDF."""
import ctypes as ct
from pathlib import Path
import subprocess

import numpy as np

from scripts.replay_final_receiver import Decision, Ticket

ROOT = Path(__file__).resolve().parents[1]
CORE = ROOT / 'native/champion'
BINS = np.r_[38:64, 1:27]
FULL_MASK = np.uint64((1 << 52)-1)


class Result(ct.Structure):
    _fields_ = [('decision', Decision), ('routine_score', ct.c_float), ('shape', ct.c_float),
                ('clutter', ct.c_float), ('gate_distance', ct.c_float), ('uniform', ct.c_uint32),
                ('reasons', ct.c_uint8), ('proposed', ct.c_uint8), ('cell', ct.c_uint8)]


def wire_bytes(h):
    wire = np.zeros((*h.shape[:-1], 64, 2), np.int8)
    wire[..., BINS, 0] = h.imag
    wire[..., BINS, 1] = h.real
    mask = np.where(np.any(h != 0, axis=-1), FULL_MASK, np.uint64(0))
    return wire.reshape(*h.shape[:-1], 128), mask


def ptr(array):
    return ct.c_void_p(array.ctypes.data)


class Runtime:
    def __init__(self, library, header, *, compiler='cc', optimization='-O2', chart_only=False):
        flags = ['-std=c11', optimization, '-ffp-contract=off', '-fno-fast-math', '-Wall',
                 '-Wextra', '-Werror', '-fPIC', '-shared', '-I', CORE, '-I', ROOT/'native']
        if chart_only:
            flags.append('-DSP_CHART_ONLY')
        subprocess.run([compiler,*flags,f'-DSP_MODEL_HEADER="{Path(header).resolve()}"',
                        CORE/'arithmetic.c', CORE/'dsp.c', CORE/'scoring.c', CORE/'policy.c',
                        ROOT/'tests/champion_bridge.c','-o',library], check=True)
        self.lib = ct.CDLL(str(library))
        self.lib.sp_host_features.argtypes = [ct.c_void_p, ct.c_void_p, ct.c_uint, ct.c_void_p]
        self.lib.sp_host_chart.argtypes = [ct.c_void_p, ct.c_uint, ct.c_void_p]
        if not chart_only:
            self.lib.sp_host_init.argtypes = [ct.c_int, ct.c_uint, ct.c_uint32, ct.c_uint32]
            self.lib.sp_host_step.argtypes = [ct.c_int, ct.c_void_p, ct.POINTER(Result), ct.c_void_p]
            self.lib.sp_host_audit.argtypes = [ct.c_int, ct.POINTER(Ticket)]
            self.lib.sp_host_state.argtypes = [ct.c_int, ct.c_void_p]
        self.lib.sp_host_features.restype = self.lib.sp_host_chart.restype = None

    def features(self, wire, mask):
        wire = np.ascontiguousarray(wire, dtype=np.int8)
        mask = np.ascontiguousarray(mask, dtype=np.uint64)
        if wire.ndim != 3 or wire.shape[1:] != (32,128) or mask.shape != wire.shape[:2]:
            raise ValueError('expected n×32×128 signed wire bytes and n×32 occupied-tone masks')
        out = np.empty((len(wire), 48), dtype=np.float32)
        self.lib.sp_host_features(ptr(wire),ptr(mask),len(wire),ptr(out))
        return out

    def chart(self, x):
        x = np.ascontiguousarray(x, dtype=np.float32)
        out = np.empty((len(x),58), np.float32)
        self.lib.sp_host_chart(ptr(x),len(x),ptr(out))
        return out

    def init(self, cap, active, audit, historical=False):
        self.historical = int(historical)
        if not self.lib.sp_host_init(self.historical, cap, active, audit):
            raise ValueError('invalid controller parameters')

    def step(self, x):
        result = Result()
        leaves = np.full(112,255,np.uint8)
        if not self.lib.sp_host_step(self.historical,ptr(x),ct.byref(result),ptr(leaves)):
            raise ValueError('controller refused report')
        return result, leaves

    def reply(self, ident, label, now, *, adjudicated=True, prior=False):
        return self.lib.sp_host_reply(self.historical, ident, label, int(adjudicated), now, int(prior))

    def audit(self):
        ticket = Ticket()
        return ticket if self.lib.sp_host_audit(self.historical,ct.byref(ticket)) else None

    def state(self):
        words = np.zeros(407 if self.historical else 216, dtype='<u4')
        self.lib.sp_host_state(self.historical,ptr(words))
        return words
