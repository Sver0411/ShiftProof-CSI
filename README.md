# ShiftProof-CSI

**English** | [简体中文](README.zh-CN.md)

[![RF Invariance](https://img.shields.io/badge/RF%20Nuisance%20Cancellation-9.10e--15%20Max%20Error-16a34a?style=flat-square)](#results)
[![Cross-Room Precision](https://img.shields.io/badge/Cross--Room%20Precision-97.8%25%20%C2%B7%200%20False%20Falls-0284c7?style=flat-square)](#results)
[![ESP32-S3 RAM](https://img.shields.io/badge/ESP32--S3%20RAM-7%2C696%20B%20%C2%B7%200%20B%20Heap-b9770e?style=flat-square)](#results)
[![Audit](https://img.shields.io/badge/Offline%20Audit-18%2F18%20Checks%20Pass-6c3483?style=flat-square)](#reproduce)
[![License: MIT](https://img.shields.io/badge/License-MIT-475569?style=flat-square)](LICENSE)

**ShiftProof-CSI turns ordinary 20 MHz Wi-Fi on ESP32-S3 microcontrollers into a camera-free indoor activity and fall sensor — cancelling per-packet chip distortion to machine precision, fitting inside `7,696 B` of RAM, and shipping with a live two-board web demo.**

[How It Works](#how-it-works) · [Results](#results) · [Live ESP32-S3 Demo](#live-esp32-s3-demo) · [Reproduce](#reproduce) · [Scope & Hardware Roadmap](#scope--hardware-roadmap)

---

## Why This Matters

Ordinary Wi-Fi signals bounce off walls, furniture, and moving people, carrying enough information across 52 subcarriers to sense walking, sitting, falls, and breathing without a single camera. In practice, moving a Wi-Fi sensor into a new room breaks down for three reasons:

- **Wi-Fi chips jitter on every packet.** Automatic gain control randomly rescales amplitude, while unsynchronized clocks rotate and tilt carrier phases — causing raw CSI features to collapse across devices and days.
- **Standard frequency features cannot tell time direction.** A fall and someone standing back up in reverse produce virtually identical Fourier power spectra.
- **Unseen rooms create false alarms, while MCUs have tiny memory.** Naive classifiers cry wolf in unfamiliar rooms and rely on heavy floating-point models that exceed microcontroller RAM.

---

## How It Works

ShiftProof-CSI solves these problems end-to-end in a tiny, bit-exact ISO C11 pipeline:

- **Mathematical "optical stabilization."** Symmetric subcarrier triple ratios and half-band power tilts algebraically cancel per-packet gain, phase offset, and frequency slope down to **`9.10 × 10⁻¹⁵`** without pilot calibration ([Proofs](docs/THEORY_AND_PROOFS.md)).
- **Time-ordered motion features.** A 48-coordinate representation pairs spectral energy with burst onset/settling asymmetry, posture-step fits, and a 16-second breathing branch — cleanly separating real falls from reversed motion ([Feature theory](docs/FEATURE_THEORY.md)).
- **Abstain instead of crying wolf.** A calibrated zero-query gate emits a label or fall alert only when signal quality and confidence pass, safely withholding uncertain windows instead of spamming false alarms.
- **Fits in `< 8 KiB` RAM with bit-exact C11.** Streams all features across just two packet slots using **`7,696 B`** total RAM and **0 B** project heap on ESP32-S3, matching the Python reference bit-for-bit across `27,648` windows.

```mermaid
flowchart LR
    A["ESP32-S3 20 MHz Wi-Fi CSI<br/>(52 Subcarriers @ 4 Hz)"] -->|"1. Algebraic Cleanup"| B["RF Nuisance Sanitizer<br/>(Cancels Gain/Phase to 9.1e-15)"]
    B -->|"2. Time-Ordered Sketch"| C["48-Dim Motion &<br/>16 s Breathing Features"]
    C -->|"3. Bit-Exact C11"| D["Zero-Alloc Scorer<br/>(7,696 B RAM · 0 B Heap)"]
    D -->|"4. Quality & Confidence Gate"| E["Activity / Fall Alert<br/>or Safe Abstention"]
```

![Packet RF nuisance invariance and additive static reflector obstruction](assets/rf_invariance.svg)

---

## Results

| Benchmark | ShiftProof-CSI | Notes & Comparison |
|---|---|---|
| **Per-packet RF invariance** | **`9.10 × 10⁻¹⁵`** max feature error | Across `0.001×–984×` gain, arbitrary phase & linear slope |
| **Time-ordered fall separation** | **+20.3 pp** cross-room / **+19.3 pp** care fall recall | Over unordered Fourier/envelope spectra on identical rooms |
| **Unseen-room precision (zero queries)** | **97.8%** accepted precision · **0/1,152** false falls (`0.0%` FAR) | **+2.98 pp** over matched service envelope across `24` unseen rooms |
| **Bit-exact ISO C11 parity** | **27,648 / 27,648** exact window matches | Byte-identical `22.6 MB` trace across `arm64` and `x86-64` |
| **ESP32-S3 firmware build** | **7,696 B** RAM · **0 B** heap · **ESP-IDF v5.4.4** | Clean repeat builds reproduce all flash images **byte-for-byte** |

We also prove and demonstrate the physical boundary of single-link sensing (Theorem 1b): because static wall reflections add to human motion before chip distortion, moving a static reflector can shift response by orders of magnitude, and tangent motion is far less visible than radial motion. Full sealed tables and stress boundaries are in [docs/RESULTS.md](docs/RESULTS.md).

![Forward vs time-reversed fall asymmetry and bistatic reflector sensitivity](assets/temporal_visibility.svg)

![Sealed multi-room evaluation and stress boundaries](assets/sealed_frontier.svg)

---

## Live ESP32-S3 Demo

The [demo/](demo/README.md) directory includes ready-to-flash ESP-IDF firmware (`tx_beacon/` + `rx_shiftproof_usb/`) running the real C11 core on silicon plus a zero-dependency bilingual (`EN / 中文`) web dashboard with guided 2-minute room calibration:

```sh
python3 demo/build_and_flash.py demo/tx_beacon --port /dev/cu.usbmodem1101
python3 demo/build_and_flash.py demo/rx_shiftproof_usb --port /dev/cu.usbmodem101
python3 demo/web_dashboard.py --port /dev/cu.usbmodem101 --http-port 8766
```

---

## Reproduce

Verified with **Python 3.9+**, **NumPy**, **SciPy**, and a **C11 compiler** (`requirements.txt`):

```sh
# 1. Run all 18 automated audit checks (theorems, C11 parity, sealed multi-room
#    cohorts, Markdown links, and figure hash integrity)
python3 scripts/audit_all.py

# 2. Replay the canonical C11 receiver across all 27,648 windows
python3 scripts/shiftproof.py replay-receiver --trace /tmp/shiftproof-trace.bin.gz --output /tmp/shiftproof-parity.json

# 3. Cross-compile & verify byte-reproducible ESP32-S3 firmware (requires ESP-IDF v5.4.4)
python3 scripts/shiftproof.py build-esp32s3 --work /tmp/shiftproof-esp32s3 --out /tmp/shiftproof-s3-evidence
```

| Path | Contents |
|---|---|
| `native/` | Zero-allocation canonical ISO C11 receiver, feature extractor, and ESP32-S3 components ([native/README.md](native/README.md)) |
| `demo/` | Two-board ESP32-S3 firmware + live bilingual web dashboard & room calibrator ([demo/README.md](demo/README.md)) |
| `experiments/` & `scripts/` | 52-tone HT20 CSI physics simulator, 18-check auditor ([audit_all.py](scripts/audit_all.py)), unified CLI ([shiftproof.py](scripts/shiftproof.py)), and matplotlib figure generators |
| `docs/` & `results/` | Proofs ([THEORY_AND_PROOFS.md](docs/THEORY_AND_PROOFS.md)), feature theory ([FEATURE_THEORY.md](docs/FEATURE_THEORY.md)), deployment spec ([DEPLOYMENT.md](docs/DEPLOYMENT.md)), sealed results, and [audit.json](results/audit.json) |

---

## Scope & Hardware Roadmap

All multi-room benchmarks (`24` unseen rooms), formal proofs, `27,648`-window bit-exact C11 replays, byte-reproducible ESP32-S3 builds, and live two-board room calibration demo are verified in this release. Multi-room over-the-air human-subject field trials and multi-person concurrent sensing are documented as next-stage evaluation protocols in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) and [docs/RESULTS.md](docs/RESULTS.md).

---

## License & Research Stack

Released under the [MIT License](LICENSE).

Part of a 4-layer AIoT & CPS research stack: **L1** **ShiftProof-CSI** · [SensorTrust](https://github.com/Sver0411/SensorTrust) | **L2** [TAIS](https://github.com/Sver0411/TAIS) · [AdaptiveSense](https://github.com/Sver0411/AdaptiveSense) | **L3** [PQ-Slipstream](https://github.com/Sver0411/PQ-Slipstream) · [IoT-MPQUIC-Scheduler](https://github.com/Sver0411/IoT-MPQUIC-Scheduler) · [NetAdapt-IoT](https://github.com/Sver0411/NetAdapt-IoT) · [sqrtw-aoi-csit-artifacts](https://github.com/Sver0411/sqrtw-aoi-csit-artifacts) | **L4** [SafeAge-ROS2](https://github.com/Sver0411/SafeAge-ROS2) · [AgriTinyVision](https://github.com/Sver0411/AgriTinyVision) · [EdgeFaultLab](https://github.com/Sver0411/EdgeFaultLab)
