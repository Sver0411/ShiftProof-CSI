# ShiftProof-CSI

**English** | [简体中文](README.zh-CN.md)

[![RF Invariance](https://img.shields.io/badge/RF%20Nuisance%20Cancellation-9.10e--15%20Max%20Error-16a34a?style=flat-square)](#headline-results-at-a-glance)
[![Cross-Room Precision](https://img.shields.io/badge/Cross--Room%20Precision-97.8%25%20%C2%B7%200%2F1%2C152%20False%20Falls-0284c7?style=flat-square)](#headline-results-at-a-glance)
[![Bit-Exact C11](https://img.shields.io/badge/ISO%20C11%20Parity-27%2C648%2F27%2C648%20Windows-b9770e?style=flat-square)](#canonical-c11-and-esp32-s3-firmware-evidence)
[![ESP32-S3 RAM](https://img.shields.io/badge/ESP32--S3%20RAM-7%2C696%20B%20(%3C8%20KiB)%20%C2%B7%200%20B%20Heap-6c3483?style=flat-square)](#canonical-c11-and-esp32-s3-firmware-evidence)
[![License: MIT](https://img.shields.io/badge/License-MIT-475569?style=flat-square)](LICENSE)

> **Physics-Invariant Single-Link Wi-Fi CSI Phase Sanitization, Fundamental Observability Limits, and Zero-Allocation ISO C11 Inference for Commodity 20 MHz ESP32-S3 Sensing**  
> Proves exact algebraic cancellation of packetwise AGC/RPO/CFO/SFO nuisance (`9.10 × 10⁻¹⁵`), establishes a sharp single-link static-multipath impossibility obstruction, introduces time-ordered RF motion features (`+19.3 to +20.3 pp` fall recall over unordered spectra), and compiles into a **7,696 B RAM**, byte-reproducible **ESP-IDF v5.4.4** ESP32-S3 firmware image.

[Headline Results](#headline-results-at-a-glance) · [Architecture](#system-architecture) · [Visual Highlights](#visual-highlights) · [Sealed Evaluation](#sealed-multi-room-evaluation) · [C11 & ESP32-S3 Evidence](#canonical-c11-and-esp32-s3-firmware-evidence) · [Reproduce](#quick-start-and-reproduction) · [Repository Layout](#repository-layout)

---

## Headline Results at a Glance

Verified across **24-room sealed multi-room cohorts** (`1,536` windows / `384` falls / `1,152` nonfalls per arm), **209–235 locked causal comparators**, **27,648** bit-exact C11 windows, and clean **ESP-IDF v5.4.4** cross-compilations (**18/18** automated audit checks passing):

| Capability / Benchmark | **ShiftProof-CSI (Ours)** | Impact & Honest Comparison |
|---|---|---|
| **Exact RF Nuisance Cancellation (Theorem 1a)** | **`9.10 × 10⁻¹⁵`** max feature error across `0.001×–984×` AGC gain, arbitrary RPO/CFO & linear SFO | Cancels packetwise hardware impairments to machine precision (`3.33 × 10⁻¹⁶` post-closure DC error) without pilot calibration |
| **Single-Link Observability Limit (Theorem 1b)** | Proves **no map** is jointly invariant to packet gain and additive static multipath without collapsing to a constant | Controlled 5 mm witness: radial step shifts path length **2.948 mm** vs. **0.000859 mm** tangent; relocating one static reflector shifts response by **3 orders of magnitude** (`6.60e-11 → 7.03e-8`) |
| **Extended Cross-Room Service (Zero-Query Cap 0)** | **545** correct · **12** wrong (**97.8%** accepted precision) · **99/384** fall hits · **0/1,152** false falls (`0.0%` FAR) | Beats matched retrospective comparator service envelope by **+2.98 pp** (**+4.53 pp** in Care Events: `377/438` = **86.1%** precision, `1.48%` FAR); no mixture of 209 comparators matches both endpoints at cap-zero costs |
| **Ordered Temporal Representation Ablation** | **+20.31 pp** cross-room & **+19.27 pp** care-event public fall recall over unordered Fourier/envelope spectra | Earlier aligned cohort reaches **681** correct / **37** wrong (**94.8%** precision) and **138/384** fall hits at **0/1,152** false falls (`0.0%` FAR), vs. `53` correct / `24` falls for `TT-BCC` |
| **Bit-Exact Canonical ISO C11 Kernel** | **27,648 / 27,648** exact feature, score, decision & state parity (`3,295` replies, `-ffp-contract=off`) | Standalone C11 runner emits a **byte-identical 22,579,440 B** trace across **arm64** and **x86-64**; resolves room `25008` window `57` discontinuity to identical IEEE-754 bits `3e992a59` |
| **Byte-Reproducible ESP32-S3 Firmware** | **7,696 B** total charged RAM (**496 B below 8 KiB**) · **0 B** project heap · **ESP-IDF v5.4.4 / Xtensa GCC 14.2.0** | Two independent clean builds reproduce all **7 target objects** and all **3 flash images** (`app`, `bootloader`, `partition table`) **byte-for-byte** |

---

## Why Single-Link Wi-Fi CSI Fails Across Rooms

Commodity 20 MHz 52-tone Wi-Fi CSI (`esp-csi` HT20/LLTF) faces three coupled physical and systems barriers when deployed in unseen rooms:

1. **Packetwise RF corruption:** Every packet arrives multiplied by unknown AGC gain $g_n$, random phase offset (RPO/CFO) $\theta_n$, and linear subcarrier phase slope (SFO/timing) $\beta_n$. Raw amplitudes and unwrapped phases degrade sharply across devices and days.
2. **Static multipath entanglement (Theorem 1b):** Because static room reflections $S_k$ add to moving paths $D_{nk}$ *before* multiplicative RF corruption, arbitrary room geometry alters how much motion survives sanitization—creating blind geometries (tangent trajectories, specular-only paths) that no single-link feature can magically erase.
3. **Time-reversal symmetry & edge memory limits:** Standard DFT power spectra are blind to time order (a fall and its time-reversed rise have identical Fourier power), while naive float64/Python prototypes diverge across compilers and exceed microcontroller RAM budgets.

---

## System Architecture

```mermaid
flowchart LR
    A["ESP32-S3 HT20 LLTF CSI<br/>(52 Signed int8 I/Q Tones @ 4 Hz)"] --> B["Bounded Triple-Closure &<br/>Adjacent-Edge Sanitizer"]
    B -->|"Cancels AGC / RPO / SFO<br/>(9.10e-15 Error)"| C["48-Coord Ordered Motion &<br/>16 s Breathing-Band Sketch"]
    C --> D["Canonical ISO C11 Scorer<br/>(-ffp-contract=off · 0 B Heap)"]
    D --> E["Frozen Source-Calibrated Gate<br/>(Default Zero-Query Cap 0)"]
    E -->|"48 B Little-Endian Frames<br/>(UART1 Ring)"| F["Public Class / Fall Alert<br/>or Safe Abstention"]
    C -.->|"Source Subspace Residual &<br/>Quality/MAD Monitor"| E
```

ShiftProof-CSI combines four rigorously audited components:

1. **Exact Nuisance-Cancelling Quotient & Disjoint Robust Pooling:** Computes bounded complex triple closures $q = 2a\overline{b}/(|a|^2+|b|^2)$ ($a = H_{k-8}H_{k+8}$, $b = H_k^2$), half-band power tilts, adjacent-edge phase shapes, and clipped medians over tone-disjoint triples—cancelling arbitrary packetwise $g_n e^{i(\theta_n + k\beta_n)}$ exactly ([Proofs & witnesses](docs/THEORY_AND_PROOFS.md)).
2. **48-Coordinate Time-Ordered Motion Representation:** Augments retained Goertzel spectral powers with burst onset/duration/settling asymmetry, two-plateau step vs. harmonic fits, signed early-to-late tilt displacement, and a 16-second breathing-band branch—breaking time-reversal blindness ([Feature theory](docs/FEATURE_THEORY.md)).
3. **Frozen Zero-Query Selective Release Policy:** Pairs a dedicated fall cut with source-calibrated class-local routine correctness readouts and quality/clutter screens. Because sealed experiments confirmed paid active queries (cap 8) added **0** incremental releases or fall hits (`4,096` room-paired bootstrap draws), the shipped default spends **zero queries** ([Full results](docs/RESULTS.md)).
4. **Streaming Canonical ISO C11 & ESP32-S3 Firmware:** Keeps only two tagged packet slots (`N` and `N+1`), streams sufficient statistics without a resident 52-complex-float frame buffer, fits in **7,696 B** charged RAM, and reproduces every flash image byte-for-byte ([Deployment spec](docs/DEPLOYMENT.md)).

---

## Visual Highlights

### 1. Machine-Precision RF Invariance and the Static-Reflector Obstruction

<p align="center">
  <img src="assets/rf_invariance.svg" alt="Packet RF nuisance invariance and additive static reflector obstruction" width="100%"/>
</p>

- **Left:** Under arbitrary per-packet AGC gain (`0.001×–984×`), RPO/CFO, and linear SFO, ShiftProof-CSI's quotient features stay invariant to **`9.10 × 10⁻¹⁵`** while raw amplitude and unwrapped phase collapse.
- **Right:** Adding a single static reflector $S_k$ shifts the observable feature vector by up to **`0.282`**—providing a constructive physical witness for **Theorem 1b** (joint gain + static-multipath invariance is algebraically impossible on a single uncalibrated link).

---

### 2. Breaking Time-Reversal Blindness and Quantifying Bistatic Visibility

<p align="center">
  <img src="assets/temporal_visibility.svg" alt="Forward vs time-reversed fall asymmetry and bistatic reflector sensitivity" width="100%"/>
</p>

- **Left:** A forward fall and its time reversal share identical Fourier power spectra (max diff `1.67 × 10⁻¹⁶` across the first 20 spectral/envelope coordinates), whereas ShiftProof-CSI's ordered burst/settling and signed displacement coordinates separate them cleanly—driving a **+20.31 pp** cross-room and **+19.27 pp** care-event gain in public fall recall.
- **Right:** Holding transmitter, receiver, and a 5 mm displacement fixed, radial motion changes bistatic path length by **2.948 mm** vs. **0.000859 mm** for tangent motion, and moving one static reflector varies peak tilt increment energy from `6.60 × 10⁻¹¹` to `7.03 × 10⁻⁸`.

---

### 3. Sealed Multi-Room Evaluation and Matched Causal Envelopes

<p align="center">
  <img src="assets/sealed_frontier.svg" alt="Sealed multi-room query-cap sweep with frozen controls and matched retrospective envelopes" width="100%"/>
</p>

- Evaluates ShiftProof-CSI and **209–235** causal comparators on identical 24-room (`1,536`-window) sealed clocks with strict unopened-label permutation guards.
- Demonstrates both the strength of selective zero-query release (**97.8%** cross-room precision, **0.0%** false fall rate, **+2.98 / +4.53 pp** over matched service envelopes) and the honest performance envelope against single-endpoint fall baselines (e.g., `Frozen-Gate Baseline (cut 4)` achieves higher fall recall at the cost of **6.42% FAR** in care events).

---

### 4. Multi-Room Stress Boundaries and Corruptions

<p align="center">
  <img src="assets/sealed_stress.svg" alt="Multi-room stress boundaries under SNR, impulse, tone corruption, and continuous trajectories" width="100%"/>
</p>

- Maps exact operating and failure regimes across packet impulses (`109` vs. `27` fall hits over clean-only control), deep fades, secondary movers, tone corruption, and `0 dB` SNR (where quality gating suppresses erroneous releases down to `3/1,536` vs. `1,533/1,536` while honestly flagging `0` fall recall at `0 dB`).

---

## Sealed Multi-Room Evaluation

Each row runs on **1,536 sequential 8-second windows** (`24` unseen rooms × `64` windows: `384` staged falls, `1,152` nonfalls); releasing any label on an unknown activity counts as wrong ([Complete tables & continuous-trajectory study](docs/RESULTS.md)):

| Cohort & Policy | Correct / 1,536 | Wrong / 1,536 | Accepted Precision | Fall Hits / 384 | False Falls / 1,152 (FAR) | Paid Queries |
|---|---:|---:|---:|---:|---:|---:|
| **Extended Cross-Room, `ShiftProof-CSI` (cap 0, default)** | **545** | **12** | **97.8%** | **99** | **0 (0.00%)** | **0** |
| Extended Cross-Room, `ShiftProof-CSI` (cap 8) | 545 | 12 | 97.8% | 99 | 0 (0.00%) | 103 |
| Extended Cross-Room, `Frozen-Gate Baseline (cut 4)` | 677 | 31 | 95.6% | 222 | 2 (0.17%) | 0 |
| **Extended Care Events, `ShiftProof-CSI` (cap 0, default)** | **377** | **61** | **86.1%** | **100** | **17 (1.48%)** | **0** |
| Extended Care Events, `ShiftProof-CSI` (cap 8) | 377 | 61 | 86.1% | 100 | 17 (1.48%) | 85 |
| Extended Care Events, `Frozen-Gate Baseline (cut 4)` | 503 | 118 | 81.0% | 217 | 65 (5.64%) | 0 |
| **Earlier Cross-Room, `Aligned Ordered-Feature` (cap 0)** | **681** | **37** | **94.8%** | **138** | **0 (0.00%)** | **0** |
| Earlier Cross-Room, `TT-BCC` (block recalibration) | 53 | — | — | 24 | — | — |

*Scientific honesty note:* At ShiftProof-CSI's observed `(Q, W, FAR)` costs, the extended cap-0 controller exceeds the matched retrospective service envelope by **+2.98 pp** (cross-room) and **+4.53 pp** (care), and no mixture of the 209 locked comparators jointly matches both service and fall hits at those costs. However, single-endpoint fall recall trails the retrospective fall envelope, and both fresh arms fall short of 50% coverage, 50% recall, and +5 pp service targets.

---

## Canonical C11 and ESP32-S3 Firmware Evidence

| Verification Layer | Audited Scope & Measured Outcome | Artifact |
|---|---|---|
| **Host Bit-Exact C11 Replay** | **27,648 / 27,648** exact feature, score, decision, leaf, and state matches across two `-ffp-contract=off` C11 builds (`432` sessions, `884,736` slots, `3,295` matched replies) | [results/extended_care/parity.json](results/extended_care/parity.json) |
| **Cross-Architecture & Boundary Parity** | Standalone C11 runner emits a **byte-identical 22,579,440 B** trace on **arm64** and **x86-64**; resolves room `25008` window `57` (`0.184376` historical float split) to identical bits `3e992a59` | [results/extended_care/host_architecture_parity.json](results/extended_care/host_architecture_parity.json) |
| **ESP32-S3 RAM & Flash Footprint** | **ESP-IDF v5.4.4** / **Xtensa GCC 14.2.0**: **7,696 B** total charged RAM (`3,600 B` project mutable storage + `4,096 B` main-task reserve, **496 B below 8 KiB**), **0 B** project heap, `600,848 B` app image | [results/extended_care/deployment/esp32s3.json](results/extended_care/deployment/esp32s3.json) |
| **Byte-for-Byte Reproducible Builds** | Two independent clean SDK builds match byte-for-byte across all **7 target objects**, `app`, `bootloader`, `partition table`, and linker `.map` (`18/18` audit checks passing) | [results/extended_care/deployment/repeat_build.json](results/extended_care/deployment/repeat_build.json) |

---

## Quick Start and Reproduction

Verified with **Python 3.9+**, **NumPy 2.0.2**, **SciPy 1.13.1**, and a **C11 compiler** (`requirements.txt` lists exact Python packages).

```sh
# 1. Run all 18 automated audit checks (theorems, C11 parity, sealed multi-room
#    & extended care studies, Markdown links, SVG vector & hash integrity)
python3 scripts/audit_all.py

# 2. Replay the canonical C11 receiver across all 27,648 windows
python3 scripts/shiftproof.py replay-receiver \
  --trace /tmp/shiftproof-trace.bin.gz \
  --output /tmp/shiftproof-parity.json

# 3. Replay the extended care-event study and regenerate all tables & 6 vector SVGs
python3 scripts/shiftproof.py study replay
python3 scripts/shiftproof.py tables
python3 scripts/shiftproof.py figures

# 4. Cross-compile & verify byte-reproducible ESP32-S3 firmware (requires ESP-IDF v5.4.4)
python3 scripts/shiftproof.py build-esp32s3 \
  --work /tmp/shiftproof-esp32s3 \
  --out /tmp/shiftproof-s3-evidence

# 5. Optional: Live two-board ESP32-S3 bilingual web dashboard (EN/中文, English default) & guided room calibration
python3 demo/build_and_flash.py demo/tx_beacon --port /dev/cu.usbmodem1101
python3 demo/build_and_flash.py demo/rx_shiftproof_usb --port /dev/cu.usbmodem101
python3 demo/web_dashboard.py --port /dev/cu.usbmodem101 --http-port 8766
```

---

## Repository Layout

| Path | Description |
|---|---|
| `native/` | Zero-allocation canonical ISO C11 receiver, streaming feature extractor, UART1 protocol codec, and ESP32-S3 firmware components ([native/README.md](native/README.md)) |
| `demo/` | Interactive two-board ESP32-S3 hardware demo (`tx_beacon/` + `rx_shiftproof_usb/`) and zero-dependency bilingual (`EN / 中文`) live web dashboard with guided room calibration ([demo/README.md](demo/README.md)) |
| `scripts/` | Unified CLI ([shiftproof.py](scripts/shiftproof.py)), 18-check auditor ([audit_all.py](scripts/audit_all.py)), RF reference & theorem verifiers, and vector SVG generators |
| `experiments/` | Physics-based 52-tone HT20 CSI simulator and locked causal comparator baselines ([experiments/incumbents/README.md](experiments/incumbents/README.md)) |
| `docs/` | Complete technical record: [RESULTS.md](docs/RESULTS.md), [THEORY_AND_PROOFS.md](docs/THEORY_AND_PROOFS.md), [FEATURE_THEORY.md](docs/FEATURE_THEORY.md), [DEPLOYMENT.md](docs/DEPLOYMENT.md), and [PAPER_BLUEPRINT.md](docs/PAPER_BLUEPRINT.md) |
| `assets/` | Six publication-grade vector SVG figures pinned to source/data SHA-256 hashes |
| `results/` | Sealed multi-room ledgers, extended study seal ([seal.json](results/extended_care/seal.json)), parity receipts, ESP32-S3 link digests, and [audit.json](results/audit.json) |

---

## Scope and Honest Limitations

- **Simulation vs. over-the-air hardware:** All multi-room and continuous-trajectory cohorts are physics-simulated under the HT20/LLTF integer-I/Q model. Physical ESP32-S3 over-the-air paired capture, on-board Xtensa runtime latency/power, live Wi-Fi radio losses, and IRB-approved human-subject field trials remain open future work (full measurement protocol in [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) and [docs/PAPER_BLUEPRINT.md](docs/PAPER_BLUEPRINT.md)).
- **Known physical failure boundaries:** Multiple concurrent movers, `0 dB` SNR, narrowband tone corruption, bistatic tangent trajectories, and hidden semantic label swaps remain fundamental hard failure modes and are quantified transparently in [docs/RESULTS.md](docs/RESULTS.md).
- **Seal scope:** Published SHA-256 seals guarantee local source/model integrity prior to confirmation; independent external timestamping and third-party outcome custody are reserved for physical field studies.

---

## License and Research Stack

Released under the [MIT License](LICENSE).

`ShiftProof-CSI` belongs to **L1 · Reliable Sensing & Wireless Physics** of a reproducible 4-layer AIoT & CPS systems research stack:

- **L1 · Reliable Sensing & Wireless Physics:** [ShiftProof-CSI](https://github.com/Sver0411/ShiftProof-CSI) · [SensorTrust](https://github.com/Sver0411/SensorTrust)
- **L2 · Adaptive Observation:** [AdaptiveSense](https://github.com/Sver0411/AdaptiveSense) · [TAIS](https://github.com/Sver0411/TAIS)
- **L3 · Freshness & Lossy Links:** [sqrtw-aoi-csit-artifacts](https://github.com/Sver0411/sqrtw-aoi-csit-artifacts) · [IoT-MPQUIC-Scheduler](https://github.com/Sver0411/IoT-MPQUIC-Scheduler) · [NetAdapt-IoT](https://github.com/Sver0411/NetAdapt-IoT) · [EventGuard-LoRa](https://github.com/Sver0411/EventGuard-LoRa)
- **L4 · Resilience & CPS Control:** [SafeAge-ROS2](https://github.com/Sver0411/SafeAge-ROS2) · [EdgeFaultLab](https://github.com/Sver0411/EdgeFaultLab) · [TinyEdgeBench](https://github.com/Sver0411/TinyEdgeBench) · [AgriTinyVision](https://github.com/Sver0411/AgriTinyVision) · [AgriTwin-CPS](https://github.com/Sver0411/AgriTwin-CPS) · [Smart-Agriculture-Edge-AI](https://github.com/Sver0411/Smart-Agriculture-Edge-AI)
