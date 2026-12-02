# ShiftProof-CSI

ShiftProof-CSI investigates which motion survives the removal of receiver gain and phase nuisance from a single 20 MHz Wi-Fi CSI link. The strongest result is the observability limit. A fixed 5 mm radial displacement can produce a much larger response than a tangent displacement, and relocating a static reflector can change that response by orders of magnitude. The receiver uses ordered link-derived motion features and keeps a frozen, zero-query release policy as its default. [Proofs and controlled witnesses](docs/THEORY_AND_PROOFS.md)

## Sealed Multi-Room Evaluation

Each row uses the full clock of 1,536 synthetic windows with 384 staged falls and 1,152 nonfalls. A release on an unknown counts as wrong.

| Cohort and policy | Correct | Wrong | Fall hits | False falls | Paid |
| --- | ---: | ---: | ---: | ---: | ---: |
| Extended cross-room, ShiftProof-CSI cap 0 | 545 | 12 | 99 | 0 | 0 |
| Extended cross-room, ShiftProof-CSI cap 8 | 545 | 12 | 99 | 0 | 103 |
| Extended care events, ShiftProof-CSI cap 0 | 377 | 61 | 100 | 17 | 0 |
| Extended care events, ShiftProof-CSI cap 8 | 377 | 61 | 100 | 17 | 85 |
| Earlier cross-room, Aligned Ordered-Feature Policy cap 8 | 673 | 37 | 133 | 0 | 191 |
| Earlier cross-room, Aligned Ordered-Feature Policy cap 0 | 681 | 37 | 138 | 0 | 0 |
| Earlier cross-room, Frozen-Gate Baseline (cut 4) | 737 | 25 | 224 | 0 | 0 |
| Earlier care events, Frozen-Gate Baseline (cut 4) | 540 | 116 | 214 | 74 | 0 |

The fresh paid gate changed zero public decisions. At the observed ShiftProof-CSI query, wrong-release and false alarm rate (FAR) ceilings, the fresh correct-service point exceeds the retrospective comparator envelope by 2.98 and 4.53 percentage points in cross-room and care. The fall-recall comparisons remain below their envelopes. Both fresh arms miss 50% coverage, 50% recall and the +5-point service target. The earlier Frozen-Gate Baseline at cut 4 has 6.42% FAR in care. [Full counts, controls and continuous event evaluation](docs/RESULTS.md)

![Sealed multi-room query-cap sweep with frozen controls and matched envelopes](assets/sealed_frontier.svg)

## Receiver and evidence

The receiver keeps two tagged packet slots and scores every 32 scheduled slots at 4 Hz. The feature extractor combines ordered burst and settling statistics, adjacent-edge shape, and robust pooling over disjoint tone triples. A source subspace residual monitors shape change. Source-conditioned correctness readouts set the release thresholds, and the evaluation matches comparator budgets. The 16-second spectral branch reports breathing-band energy. The compact receiver pairs a dedicated fall cut with source-calibrated class-local routine correctness. [Feature details](docs/FEATURE_THEORY.md) · [Scope and failure modes](docs/RESULTS.md)

| Evidence | Measured outcome |
| --- | --- |
| Host replay of inherited signed bytes | 27,648/27,648 exact feature, score, decision and state comparisons across two C11 builds driven by Python. All 3,295 checked replies agree. Standalone arm64 and x86-64 traces also match. |
| Cross-room simulation, room 25008, window 57 | The earlier Python/C11 split produced a 0.184376 long-score difference. The shared kernel gives long-score bits `3e992a59` in both builds and preserves the archived public and forced outcomes. |
| ESP32-S3 linkage | ESP-IDF v5.4.4, Xtensa GCC 14.2.0, 3,600 B project mutable objects plus 4,096 B main-task reserve. Seven target objects and all three flash images rebuild byte for byte. |
| Physical ESP32-S3 and participants | On-air paired capture, target runtime trace, radio loss, power, live stack and human field evaluation are unmeasured. |

[Host parity](results/extended_care/parity.json) · [Target link evidence](results/extended_care/deployment/esp32s3.json) · [Deployment and deadlines](docs/DEPLOYMENT.md)

## Reproduce

The evidence was generated with Python 3.9.6, NumPy 2.0.2, SciPy 1.13.1 and Apple Clang 17.0.0. Install the packages in `requirements.txt` in a local environment. The report commands regenerate the publication tables and six SVG figures.

```sh
python3 scripts/audit_all.py
python3 scripts/shiftproof.py replay-receiver --trace /tmp/shiftproof-trace.bin.gz --output /tmp/shiftproof-parity.json
python3 scripts/shiftproof.py study replay
python3 scripts/shiftproof.py tables
python3 scripts/shiftproof.py figures
python3 scripts/shiftproof.py build-esp32s3 --work /tmp/shiftproof-esp32s3 --out /tmp/shiftproof-s3-evidence
```

A new simulated study uses `scripts/shiftproof.py study develop --output DIR` followed by `confirm --output DIR`. Preserve `seal.json` before opening confirmation. The published seal records local content integrity. Independent timestamping and outcome custody require external evidence. [Audit report](results/audit.json) · [Extended study seal](results/extended_care/seal.json) · [Paper blueprint and physical study roadmap](docs/PAPER_BLUEPRINT.md)

The result tables use descriptive policy labels. The sealed inputs and machine-readable replay archives retain the identifiers recorded at evaluation time. [Evaluation protocol and public tables](docs/RESULTS.md)
