"""Independent FFT, end-to-end decision and parser checks for the compiled ABI."""
import ctypes as ct
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
from experiments.controller import FrozenModel
from experiments.simulator import REGIMES, simulate
from rf_reference import TONES, features

PTR, SIZE = ct.c_void_p, ct.c_size_t


def addr(a):
    assert a.flags.c_contiguous
    return PTR(a.ctypes.data)


def checks(lib, model_data):
    lib.test_batch.argtypes = [PTR, SIZE, PTR]
    lib.test_gate.argtypes = [PTR, SIZE, PTR, PTR, PTR]
    lib.test_session.argtypes = [PTR, PTR, SIZE, PTR, PTR, PTR]
    lib.test_parse.argtypes = [ct.c_char_p, SIZE, PTR, PTR]
    assert lib.test_edges() == 1
    model = FrozenModel.__new__(FrozenModel)
    for field in ("mean", "scale", "centroids"):
        setattr(model, field, np.asarray(model_data[field]))
    qc, qs = model_data["qclass"], model_data["qshift"]
    samples = np.concatenate([simulate(4100, regime, np.tile(np.arange(4), 4), 789)
                              for regime in REGIMES])
    zeros = np.zeros_like(samples[:1])
    masked = samples[:4].copy()
    masked[:, :7, :26] = 0
    masked[:, 11:15, 26:] = 0
    scaled = samples[:2] * np.array([1e100, 1e-100])[:, None, None]
    h = np.ascontiguousarray(np.concatenate((samples, zeros, masked, scaled)),
                             dtype=np.complex128)
    n = len(h)
    py = features(h)
    c = np.empty_like(py)
    assert lib.test_batch(addr(h), n, addr(c)) == 1
    err = float(np.max(abs(c - py)))
    np.testing.assert_allclose(c, py, rtol=1e-9, atol=3e-12)
    ref = model.predict(py, qc, qs)
    sc = np.empty((n, 5))
    masks = np.empty(n, np.uint32)
    decisions = np.empty(n, np.int32)
    assert lib.test_gate(addr(c), n, addr(sc), addr(masks), addr(decisions)) == 1
    _, _, shift, label_scores = model.score(py)
    score_error = float(np.max(np.abs(sc - np.column_stack((label_scores, shift)))))
    np.testing.assert_allclose(sc, np.column_stack((label_scores, shift)), rtol=2e-9, atol=3e-9)
    np.testing.assert_array_equal(ref[2], decisions)
    np.testing.assert_array_equal(ref[4], masks)

    # Force all three pilot/audit branches with disjoint fresh windows.
    scenarios = {}
    for branch in ("no_trigger", "known_audit", "unknown_audit"):
        pilot = np.tile(model.mean + model.scale * model.centroids[0], (5, 1))
        if branch != "no_trigger":
            pilot[:3] += model.scale * 100
        x = np.ascontiguousarray(np.concatenate((pilot, py[:24], py[24:56])))
        y = np.resize(np.arange(4, dtype=np.int32), len(x))
        if branch == "unknown_audit":
            y[7] = -4
        out = np.empty(len(x), np.int32)
        raw_masks = np.empty(len(x), dtype=np.uint32)
        summary = np.empty(4)
        assert lib.test_session(addr(x), addr(y), len(x), addr(out), addr(raw_masks), addr(summary)) == 1
        assert np.all(out[:5] == -3)
        if branch == "no_trigger":
            expected = model.predict(x[5:], qc, qs)[2]
            assert summary[0] == 2 and summary[1] == 0
            np.testing.assert_array_equal(out[5:], expected)
            np.testing.assert_array_equal(raw_masks[5:], model.predict(x[5:], qc, qs)[4])
        else:
            assert summary[1] == 24 and np.all(out[5:29] == -3)
            if branch == "unknown_audit":
                assert summary[0] == 3 and np.all(out[29:] == -2)
                np.testing.assert_array_equal(raw_masks[29:], model.predict(x[29:], qc, qs, lock=True)[4])
            else:
                qc1, qs1 = model.calibrate(x[5:29], y[5:29])
                assert summary[0] == 2
                np.testing.assert_allclose(summary[2:], [qc1, qs1], rtol=2e-10, atol=1e-10)
                expected = model.predict(x[29:], qc1, qs1)
                np.testing.assert_array_equal(out[29:], expected[2])
                np.testing.assert_array_equal(raw_masks[29:], expected[4])
        scenarios[branch] = {"labels": int(summary[1]), "scored_windows": 32 if branch != "no_trigger" else 56}
    return dict(windows=n, features_per_window=py.shape[1], scalar_features=n * py.shape[1],
                max_abs_feature_error=err, max_abs_score_error=score_error,
                equal_public_decisions=n, equal_prediction_set_masks=n,
                edge_cases=["all missing", "leading/mid-window missing halves", "1e±100 amplitude",
                            "cadence gaps, duplicate, wrap", "link filter", "nonfinite frame",
                            "threshold ties", "empty and multiple prediction sets"],
                session_parity=scenarios, parser=parser_checks(lib))


def parser_checks(lib):
    meta, tones = np.empty(6, np.int64), np.zeros(52, np.complex128)

    def parse(row):
        return lib.test_parse(row, len(row), addr(meta), addr(tones))

    real = (ROOT / "tests/fixtures/esp_get_started_row.csv").read_bytes()
    assert parse(real) == 0 and list(meta) == [0, 2751923, 13, 0, 67, 0]
    prefix = b'CSI_DATA,7,01:23:45:67:89:ab,-55,11,0,0,0,0,0,0,0,0,0,-93,0,6,0,4294967295,0,67,0,128,'
    ints = np.arange(128) * 7 - 400
    body = ('"[' + ','.join(map(str, ints)) + ']"\r\n').encode()
    for flag in (0, 1):
        assert parse(prefix + str(flag).encode() + b',' + body) == 0
        assert list(meta[:4]) == [7, 4294967295, 6, 1]
        expected = (ints[2*(TONES % 64)+1] + 1j * ints[2*(TONES % 64)]).copy()
        if flag:
            expected[TONES == 1] = 0
        np.testing.assert_array_equal(tones, expected)
    s3 = prefix + b'0,' + body
    rejects = [s3[:-5], s3 + b'garbage', s3.replace(b'400,', b'32769,', 1),
               s3.replace(b'4294967295', b'4294967296'), s3.replace(b',128,0,', b',130,0,'),
               s3.replace(b'01:23:', b'01:xy:'), s3.replace(b',128,0,', b',128,2,')]
    assert all(parse(row) == 2 for row in rejects)
    assert parse(b'boot:232') == 1
    return dict(official_row="decoded 128 values; PHY excluded (40 MHz / secondary channel)",
                official_source="https://github.com/espressif/esp-csi/blob/master/examples/get-started/README.md#csi-data-format",
                signed_tone_mappings_compared=104, malformed_rows_rejected=len(rejects))
