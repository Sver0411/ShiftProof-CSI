# Sealed simulation results

## Extended Care-Event Study

The frozen-first policy was fit on rooms 22000–22015. Rooms 23000–23005 trained the routine correctness readouts. Rooms 23006–23011 selected cuts. Separate source-test (30400–30407) and development (30600–30607) rooms completed before the local seal. Confirmation uses fresh simulated rooms 31600–31623. The inherited feature and comparator code, refit parameter objects, development weights, caps, renderer clock and input generation are pinned by hash. The seal covers local source and model hashes. The ESP32-S3 link completed after confirmation had started, and independent timestamping and label custody remain open. The evaluator gives truth to the broker only at a charged ticket's due time. Earlier decisions, state and query records are checked under a suffix label permutation. [Local protocol seal](../results/extended_care/seal.json) · [Confirmation ledger](../results/extended_care/confirmation.jsonl.gz)

| Arm and policy | Correct / 1,536 | Wrong / 1,536 | Fall hits / 384 | False falls / 1,152 | Paid / 24 rooms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Cross-room, ShiftProof-CSI, cap 0 | 545 | 12 | 99 | 0 | 0 |
| Cross-room, ShiftProof-CSI, cap 8 | 545 | 12 | 99 | 0 | 103 |
| Cross-room, Aligned Ordered-Feature Policy, cap 0 | 676 | 51 | 127 | 1 | 0 |
| Cross-room, Aligned Ordered-Feature Policy, cap 8 | 669 | 51 | 124 | 1 | 191 |
| Cross-room, Frozen-Gate Baseline (cut 4) | 677 | 31 | 222 | 2 | 0 |
| Cross-room, Source-Calibrated Frozen Gate | 762 | 84 | 99 | 0 | 0 |
| Care, ShiftProof-CSI, cap 0 | 377 | 61 | 100 | 17 | 0 |
| Care, ShiftProof-CSI, cap 8 | 377 | 61 | 100 | 17 | 85 |
| Care, Aligned Ordered-Feature Policy, cap 0 | 485 | 142 | 117 | 24 | 0 |
| Care, Aligned Ordered-Feature Policy, cap 8 | 480 | 140 | 113 | 23 | 192 |
| Care, Frozen-Gate Baseline (cut 4) | 503 | 118 | 217 | 65 | 0 |
| Care, Source-Calibrated Frozen Gate | 505 | 138 | 102 | 17 | 0 |

All 1,536 windows in each fresh primary arm passed ShiftProof-CSI’s availability screen. ShiftProof-CSI missed 285 cross-room and 284 care falls. The matched retrospective LP uses the observed ShiftProof-CSI Q, W and FAR ceilings jointly for both endpoints. The cap-eight comparator maxima were 499.16 and 307.48 expected correct labels, and 175 and 100.06 expected fall hits. The ShiftProof-CSI service gaps are +2.98 and +4.53 percentage points. Fall gaps are −19.79 and −0.015 points. Fractional counts are mixture expectations. The 4,096 room-paired bootstrap draws give exactly zero incremental correct releases and fall hits for cap eight versus the same cap-zero gate in both arms. This paired statement is distinct from sampling uncertainty of the retrospective envelope. [Exact counts, weights and paired intervals](../results/extended_care/study_summary.json)

The development-frozen service and fall mixtures exceeded at least one fixed ceiling (8 prompts per room, 8% wrong releases, 2% nonfall FAR) on both fresh arms. The descriptive LP yields a low-error service operating point. Paid prompts earned zero incremental service and the shipped default spends zero. Cross-room and care coverage were 557/1,536 and 438/1,536, and pooled accuracy was 545/557 and 377/438. Both pass 80% accuracy, a cap of eight and the 2% FAR ceiling. Both miss 50% coverage, 50% recall and +5 pp service. [Fresh confirmation receipt](../results/extended_care/study_summary.json)

A post-confirmation joint LP checked whether any mixture of the 209 locked comparators could match both correct service and fall hits under all three ceilings. No mixture does so at ShiftProof-CSI’s observed cap-zero costs. At the study's looser fixed ceilings, a retrospective zero-query mixture exceeds both endpoints in each arm. Those mixture weights use confirmation outcomes. Worst-room ShiftProof-CSI correct/all was 7/64 cross-room and 1/64 care. Worst-room recall was 1/16 and 0/16. The highest care room FAR was 3/48. [Joint dominance and worst-room counts](../results/extended_care/joint_summary.json)

### Continuous trajectories and independent event deadlines

Each continuous arm has 24 simulated rooms of 512 seconds at 4 Hz. A fixed room, continuous torso trajectory and oscillator proceed across report boundaries. The secondary mover and hard negatives remain part of the signal. Each alert can serve at most one event within eight seconds of independent onset. A fixed eight-second refractory rule merges repeats. Startup, erasures and post-horizon misses contribute to the event denominator. At matched arm and exposure, the rolling control computes over four interleaved phases for two-second strides. Stacked-reference OR uses an extra receiver and adds unmatched alerts. Both are experimental controls with extra observation or processing costs. [Field study clocks and matching rules](PAPER_BLUEPRINT.md#field-measurements-and-endpoints)

| Arm | Random-phase hits / events | Random-phase unmatched occupied / empty | 4-second phase hits | Rolling 2-second hits | Rolling unmatched occupied / empty |
| --- | ---: | ---: | ---: | ---: | ---: |
| Continuous | 18/66 | 49 / 15 | 17 | 28 | 104 / 25 |
| Fall-centered burst loss | 8/66 | 52 / 12 | 8 | 17 | 101 / 24 |
| Additional mover | 1/66 | 6 / 0 | 2 | 3 | 19 / 2 |
| 0 dB SNR | 0/66 | 8 / 5 | 0 | 0 | 9 / 8 |
| Deep fade | 13/66 | 46 / 14 | 13 | 24 | 100 / 23 |
| No falls | 0/0 | 51 / 13 | 0 | 0 | 113 / 24 |

Every arm has 44,352 occupied and 4,800 empty slots (3.08 and 0.333 simulated hours). Continuous random-phase alerts include 49 unmatched during occupancy (15.91 per occupied hour). Rolling increases hits and gives 104 unmatched occupied alerts (33.77 per occupied hour). The reference OR control yields 24/66 hits and 119 unmatched occupied alerts. Median/p95 delays among hits are 5.50/7.29 s for continuous random phase and 2.38/6.47 s for rolling. Multiple movers and 0 dB remain major failure cases. [Event clocks, misses, unmatched counts and latency](../results/extended_care/study_summary.json)

### Hidden semantic change and the audit

Swapping empty and breathing truth in the last 32 windows holds all I/Q unchanged. Fresh suffix wrong releases rise from 5 to 115 cross-room and from 31 to 97 in care. The cap-zero policy and each cap-eight broker intervention leave every public decision unchanged. No public release was suppressed by corroborated fresh contradictions in these simulated rooms. Independent adjudication, timely corroboration and coverage are necessary for a class-local quarantine. Missing replies and syntactically valid wrong replies were exercised separately. Intentional false adjudication remains possible at the broker boundary. [Intervention traces](../results/extended_care/confirmation.jsonl.gz)

The original fresh labels yield 48 cross-room and 47 care retrospective draws with 3 and 6 errors, respectively. Worst-room 95% upper error fractions are 96.6% and 100%, conditional on independently uniform seed, frozen releases and correct adjudication. The audit says little about per-room error and has no missed-fall estimand. [Receipt counts and finite-population bound](../results/extended_care/study_summary.json)

## Earlier cohort and diagnostic controls

| Inherited policy | Cross-room correct / wrong | Cross-room fall hits / false falls | Care correct / wrong | Care fall hits / false falls | Cross-room / care paid |
| --- | ---: | ---: | ---: | ---: | ---: |
| Aligned Ordered-Feature Policy, cap 0 | 681 / 37 | 138 / 0 | 506 / 121 | 129 / 27 | 0 / 0 |
| Aligned Ordered-Feature Policy, cap 8 | 673 / 37 | 133 / 0 | 500 / 120 | 125 / 26 | 191 / 192 |
| Frozen-Gate Baseline (cut 4) | 737 / 25 | 224 / 0 | 540 / 116 | 214 / 74 | 0 / 0 |
| Source-Calibrated Frozen Gate | 839 / 68 | 115 / 0 | 560 / 134 | 109 / 21 | 0 / 0 |

Each inherited arm also has 1,536 windows, 384 falls and 1,152 nonfalls. An exploratory resegmentation of the fixed decision clock yielded cross-room cap-zero hits of 138, 77, 59 and 82 at offsets 0, 2, 4 and 6 seconds. Care hits were 129, 74, 71 and 85. The inherited hidden-swap intervention raised suffix wrong releases from 18 to 137 and 62 to 160 without changing nominal public outputs. Both are exploratory replays of previously opened inputs. [Archived full counts](../results/sealed_multi_room/tables/summary.csv)

## Sealed Multi-Room Evaluation protocol

Fit used simulated rooms 22000–22015, source threshold selection used 23000–23011, and development used 24000–24011. The source-policy check used a further 12 rooms, 23500–23511. The SHA-256 seal fixed the code, source model and cuts, policy menu, mixture weights, caps and endpoints before the sealed confirmation of rooms 25000–25023. Room dimensions, endpoints, reflectors, avatars, receiver nuisance and clip timing vary by the simulation seeds. Different arms reuse room seeds for pairing. These are new synthetic rooms and device/day parameters within one simulator. [Seal and split IDs](../results/sealed_multi_room/seal.json)

Each arm has 24 sessions of 64 sequential, nonoverlapping 8-second clips, with signed integer I/Q, common masks and one decision deadline per clip. Each fall is staged within one clip. Its same-clip alert occurs at clip close and meets the simulated onset-plus-eight-second deadline. A withheld fall, a wrong class or an unavailable window is a miss. The clock covers setup and feedback waits. The worker can score immediately. The old block adapters spend their pilot and audit waits on the same clock. Issuance costs one label, including unknown, missing and retrospective requests. Active feedback arrives three decision windows later. The unopened-label permutation fixture confirms equality of earlier features, decisions, alignment state and tickets when future broker labels change. [Sealed ledger](../results/sealed_multi_room/sealed.jsonl.gz) · [Source policy validation](../results/receiver_validation/source_validation.json) · [Controller checks](../results/receiver_validation/controller_checks.json)

## Primary operating points

A public label on an unknown counts as wrong. Coverage is releases/all windows. Pooled accepted accuracy is correct/releases. Fall FAR counts false fall alerts among all nonfall windows, including unknowns. The aligned ordered-feature policy is evaluated with ticket caps from 0 to 24.

| Arm, cap eight | Coverage | Pooled accepted accuracy | Fall recall | Fall FAR | Correct/all | Wrong/all | Paid/64 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Cross-room | 710/1,536 (46.22%) | 673/710 (94.79%) | 133/384 (34.64%) | 0/1,152 (0%) | 43.82% | 37/1,536 (2.41%) | 191/24 (7.96) |
| Care events | 620/1,536 (40.36%) | 500/620 (80.65%) | 125/384 (32.55%) | 26/1,152 (2.26%) | 32.55% | 120/1,536 (7.81%) | 192/24 (8.00) |
| Low prior | 616/1,536 (40.10%) | 542/616 (87.99%) | 1/3 (33.33%) | 8/1,533 (0.52%) | 35.29% | 74/1,536 (4.82%) | 191/24 (7.96) |

The cross-room and care-event conditional room means of accepted accuracy were 94.69% and 80.22%. All 24 rooms released something in each arm. The worst-room correct/all rates were 7.81% and 6.25%, respectively. Worst-room fall recall was 12.50% and 6.25%. The worst care-event room produced five false fall alerts in 48 nonfall windows.

Cross-room correct releases by true class were 148 empty, 165 breathing, 227 walking and 133 falls, from 384 examples of each. In care events the three unknown activities produced 18/144 slow-lowering alerts, 8/144 walking-stop alerts and 0/144 furniture-impulse fall alerts. They generated 26, 20 and 33 public labels of any class, respectively. Among detected falls, simulated time from onset to report close had median/p95 of 4.13/7.02 s cross-room and 3.88/6.79 s in care events. Onset-to-alert measurements require a physical clock and delivery path. [Arm-level counts](../results/sealed_multi_room/tables/summary.csv) · [Event counts and delays](../results/sealed_multi_room/tables/event_counts.csv)

In the 12 additional source validation rooms, the source-frozen gate correctly served 259/768 windows and detected 60/192 falls at 7/576 false fall alerts. The deployed eight-ticket policy served 223/768 correctly and detected 63/192 at 8/576. The validation file includes room-resampled intervals for both policies. [Source validation](../results/receiver_validation/source_validation.json)

## Causal comparators and matched operating points

The primary menu contains 235 policy points, including the aligned policy’s cap sweep. It includes ten source cutpoints for each of four shared supervised baselines and the same-feature frozen and self-training controls, four corruption-augmented supervised variants, frozen cuts on TT-BCC and transport features, the source-median transport cut, a selectively gated binary head with activity and fall-only variants, timed and uniform tickets, ablations, and abstention. The Adjacent-Edge Subspace, TT-BCC, Source-Anchored Transport, and Robust-Triple Pooling comparators refit on the new source split and share the 64-window clock. Earlier evaluations used different clocks and target data. [Comparator provenance](../experiments/incumbents/README.md) · [Policy inventory and counts](../results/sealed_multi_room/tables/summary.csv)

Let \(Q\) be labels issued per 64 windows, \(W\) wrong releases/all windows and \(S\) correct releases/all windows. The service envelope maximizes \(S'\) at \(Q'\le Q\) and \(W'\le W\). The fall envelope also limits nonfall-window fall FAR and maximizes public fall recall. These bounds average policies across rooms. The retrospective LP learns mixture weights using confirmation outcomes. Each constituent policy runs causally with frozen source cuts or earlier paid replies. The separate frozen development mixtures carry their weights into confirmation and are marked infeasible when they exceed the measured ceiling. [Comparator envelopes and mixture weights](../results/sealed_multi_room/tables/frontier.csv)

| Cap eight | Endpoint | Aligned policy | Retrospective envelope | Gap in pp, simultaneous 95% interval | Frozen development mixture |
| --- | --- | ---: | ---: | --- | --- |
| Cross-room | Service | 43.82% | 52.79% | −8.98 [−15.96, −2.06] | 61.19%, exceeds wrong-release ceiling |
| Cross-room | Fall recall | 34.64% | 58.33% | −23.70 [−34.35, −17.89] | 58.33%, feasible |
| Care events | Service | 32.55% | 35.76% | −3.20 [−6.71, −1.05] | 32.17%, exceeds wrong-release ceiling |
| Care events | Fall recall | 32.55% | 34.87% | −2.31 [−8.99, 0.00] | 33.31%, feasible |

The intervals refit the LP on each of 2,048 paired room bootstrap draws, with Bonferroni coverage across the four primary arm-by-endpoint contrasts. They describe sampling within the simulator. At cap eight both arms meet the ≥80% pooled accuracy and ≤8-ticket goals. Both miss ≥50% coverage, ≥50% recall and the +5-point service goal. The care-event arm also misses ≤2% fall FAR. Constraining service by the observed fall FAR as well still gives negative point gaps of −6.21 and −2.42 points. The zero-query Frozen-Gate Baseline at cut 4 reaches 224/384 cross-room falls with 0/1,152 false fall alerts, at 25/1,536 wrong releases. [Frontier rows and weights](../results/sealed_multi_room/tables/frontier.csv)

| Cap | Cross-room mean paid | Cross-room correct/all · fall recall | Care-event mean paid | Care-event correct/all · fall recall |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 0 | 44.34% · 35.94% | 0 | 32.94% · 33.59% |
| 1 | 1 | 44.34% · 35.94% | 1 | 32.94% · 33.59% |
| 2 | 2 | 44.21% · 35.42% | 2 | 32.88% · 33.33% |
| 4 | 4 | 44.08% · 35.42% | 4 | 32.68% · 32.55% |
| 8 | 7.96 | 43.82% · 34.64% | 8 | 32.55% · 32.55% |
| 24 | 23.54 | 43.55% · 35.16% | 23.83 | 30.79% · 26.56% |

Service gaps are negative at every cap in both arms. In the low-error grid, at zero queries, 3.45% wrong/all and 2% fall FAR, the retrospective service envelope reaches 58.92% cross-room and 23.95% in care events. The low-prior arm draws falls with assumed probability 0.001 per clip and yields three staged events. Eight of its nine fall alerts are false. Those counts do not estimate naturally occurring fall prevalence, occupied-hour false alarm rates or clinical positive predictive value. The offline diagnostic ranks the final binary scores within each completed room. It uses future scores and supplies no deployable cut or frontier point. [Absolute low-error grid](../results/sealed_multi_room/tables/low_error.csv) · [Offline target-ranked diagnostic](../results/sealed_multi_room/tables/target_ranked_diagnostic.csv)

## What changed the outcomes

- **TT-BCC.** On the same sealed clock, TT-BCC with block recalibration served 53 cross-room and 34 care-event windows correctly and detected 24 and 14 falls, respectively. The aligned policy serves 673 and 500 and detects 133 and 125. The head, gate, setup and query allocation all change in that policy comparison. The earlier TT-BCC confirmation cohort had 48/384 public falls and 0/1,152 false falls.
- **Ordered representation.** Removing ordered features reduces public fall recall by 20.31 pp cross-room and 19.27 pp in care events. The exploratory room-paired 95% intervals for the full-minus-ablated gain are [15.10, 25.52] and [14.06, 24.74] pp. The complete refitted legacy-feature ablation also falls short. On the paired reversal of the care-event schedule, recall drops from 125 to 117 hits and correct labels from 500 to 489. A reversal is a time-order control.
- **Edge, robust and respiration branches.** Removing adjacent edges costs 2.34 and 2.86 pp of observed fall recall, with intervals touching or spanning zero. Removing robust coordinates costs 4.17 pp in each primary arm and reduces correct service. Replacing the clipped pool with a mean costs 4.69 pp in care events and has a smaller, uncertain cross-room effect. The long respiration branch changes primary fall recall by about one point with intervals spanning zero. It measures band energy. Respiratory-rate accuracy remains unmeasured.
- **Quality and alignment.** Relative to the clean-only control the quality-conditioned policy reduces severe corruption releases sharply. At 0 dB it releases 3 windows versus 1,533 and both miss all falls. Under packet impulses it detects 109 versus 27 falls with 24 versus zero false falls. Under tone corruption detection remains 2/384. Against an otherwise identical frozen controller, diagonal alignment gains 5.99 pp of cross-room and 6.25 pp of care-event fall recall, while reducing correct/all by 10.42 and 3.32 pp. The two-block alternative ties public decisions in both arms. Classifier and gate composition change after alignment.
- **Fall scores and queries.** The distinct fall head loses 6 cross-room and 5 care-event hits to the matched four-class-margin ablation at cap eight, with intervals spanning zero. Relative to zero queries, the eight-ticket policy loses eight and six correct releases, and five and four fall hits, respectively. Timed and uniform requests yield similar service. In the primary arms the median finite-block upper error fraction is about 75% and 76%, respectively, despite drawing 48 retrospective audits per arm. Those are per-session bounds from two audits each.

[Paired ablation intervals](../results/sealed_multi_room/tables/ablations.csv) · [Full policy counts](../results/sealed_multi_room/tables/summary.csv) · [Trial and audit receipts](../results/sealed_multi_room/sealed.jsonl.gz)

Mean forced macro-F1 is .744 cross-room and .640 in care events. The forced head beats raw amplitude (+.071 and +.063), unwrapped phase, PCA-linear and same-feature self-training after Holm correction within each arm. It trails the same-feature frozen readout (−.094 and −.069, adjusted \(p<.001\) in each arm). The differences versus the spectrogram MLP are negative point estimates with intervals spanning zero. These six forced contrasts describe classification before release. [Paired forced contrasts](../results/sealed_multi_room/tables/forced_contrasts.csv)

## Stress boundaries

![Inherited simulated rooms 25000–25023, source-fit cap-eight policy, exact coverage, fall and nonfall counts](../assets/sealed_stress.svg)

Through-wall at −9 to −2 dB withholds all 1,536 windows and misses all 384 falls. All reports pass the observable availability rules in that arm, but the class gate withholds every release and the controller still spends six active tickets per room. Zero-dB and combined corruption also miss all falls. Two movers produce 65/384 hits and 79/1,152 false fall alerts on the designated person's label. All-unknown slow posture produces 103/1,536 false fall alerts (6.71%). The tangent arm rotates horizontal motion and retains vertical fall motion and static interference. Its 172/384 detections are compatible with the exact first-order null proved for the controlled single displacement. Relocating a reflector at fixed endpoints changes cross-room recall from 133 to 128 hits. Dropout, tone contamination, packet impulses, the SNR ramp and combined stress all share the same decision clock. [Stress tables](../results/sealed_multi_room/tables/summary.csv) · [Controlled reflector and tangent witnesses](../results/receiver_validation/feature_checks.json)

The original radio observation experiment, field exposure at natural prevalence, older-adult daily-living sessions and clinical performance remain open. The linked image, generated HT20 pair and sealed host replay verify implementation and resource facts within their respective scopes. [Deployment evidence](DEPLOYMENT.md)
