#!/usr/bin/env python3
"""Compare shared decisions if a separate canonical ShiftProof-CSI checkout is available."""
import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
METHODS = ("raw_amplitude", "unwrapped_phase", "pca_linear", "spectrogram_mlp")
REGIMES = ("source", "cross_room", "furniture", "cross_subject", "hardware",
           "through_wall", "multi_person", "slow_posture")


def checksum(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def records(path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as stream:
        rows = {}
        for row in csv.DictReader(stream):
            if row["method"] not in METHODS or row["regime"] not in REGIMES:
                continue
            key = (row["method"], int(row["seed"]), row["regime"], int(row["window"]))
            if key in rows:
                raise ValueError(f"duplicate trial {key} in {path}")
            rows[key] = row
        return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("canonical", type=Path, help="path to the canonical benchmark checkout")
    parser.add_argument("--output", type=Path, default=ROOT / "results/common_baseline_parity.json")
    args = parser.parse_args()
    src = args.canonical.resolve()
    local_path, peer_path = (base / "results/trials.csv.gz" for base in (ROOT, src))
    local, peer = records(local_path), records(peer_path)
    if not local or local.keys() != peer.keys():
        raise ValueError("trial identity sets across the eight shared arms differ")
    matches = {method: dict(rows=0, truth_mismatches=0, raw_mismatches=0,
                            decision_mismatches=0, max_abs_gap_difference=0) for method in METHODS}
    for key, row in local.items():
        reference = peer[key]
        match = matches[key[0]]
        match["rows"] += 1
        for field, name in (("true", "truth"), ("raw", "raw"), ("decision", "decision")):
            match[name + "_mismatches"] += int(row[field] != reference[field])
        diff = abs(float(row["confidence"]) - float(reference["confidence"]))
        match["max_abs_gap_difference"] = max(match["max_abs_gap_difference"], diff)
    seeds = {key[1] for key in local}
    evidence = dict(experiment="canonical persistent-avatar comparison", regimes=REGIMES,
                    seed_range=[min(seeds), max(seeds)], methods=matches,
                    sibling_simulator_sha256=checksum(src / "experiments/simulator.py"),
                    local_simulator_sha256=checksum(ROOT / "experiments/simulator.py"),
                    local_trial_archive_sha256=checksum(local_path),
                    sibling_trial_archive_sha256=checksum(peer_path))
    args.output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(f"compared {len(local):,} predictions; evidence at {args.output}")
    if any(sum(v for k, v in m.items() if k != "rows") != 0 for m in matches.values()):
        raise SystemExit("one or more decision records differ")


if __name__ == "__main__":
    main()
