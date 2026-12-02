"""Export publication labels from the simulation reports and policy ledgers."""

import csv
import json
from pathlib import Path
import shutil
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SEALED = ROOT / "results/sealed_multi_room"
EXTENDED = ROOT / "results/extended_care"
PUBLIC_TABLES = SEALED / "tables"
TABLES = (
    "summary.csv", "frontier.csv", "event_counts.csv", "forced_contrasts.csv",
    "low_error.csv", "ablations.csv", "target_ranked_diagnostic.csv",
)
POLICIES = {
    "champion": "ShiftProof-CSI",
    "B+": "Aligned Ordered-Feature Policy",
    "A": "Adjacent-Edge Subspace",
    "B": "TT-BCC",
    "C": "Source-Anchored Transport",
    "D": "Robust-Triple Pooling",
    "b_frozen": "TT-BCC Frozen Score",
    "c_frozen": "Transport-Feature Frozen Score",
    "c_selftrain": "Transport-Feature Self-Training",
    "final_frozen": "Frozen-Gate Baseline",
    "final_selftrain": "Ordered-Feature Self-Training",
    "final_dual": "Dual-Cut Baseline",
    "fall_only": "Fall-Only Baseline",
    "frozen_calibrated": "Source-Calibrated Frozen Gate",
    "frozen_same": "Alignment-Disabled Ablation",
    "block_alignment": "Two-Block Alignment",
    "clean_only": "Clean-Only Training",
    "legacy": "TT-BCC Feature Ablation",
    "mean_pool": "Mean Pooling",
    "no_edge": "No Adjacent-Edge Features",
    "no_fall_head": "Four-Class Margin for Falls",
    "no_order": "No Ordered Features",
    "no_queries": "No Queries",
    "no_resp": "No Breathing-Band Features",
    "no_robust": "No Robust-Triple Features",
    "query_timed": "Fixed-Time Queries",
    "query_uniform": "Uniform Queries",
    "raw_amplitude": "Raw Amplitude",
    "unwrapped_phase": "Unwrapped Phase",
    "pca_linear": "PCA Linear",
    "spectrogram_mlp": "Spectrogram MLP",
    "abstain": "Always Withhold",
}
for model in ("raw_amplitude", "unwrapped_phase", "pca_linear", "spectrogram_mlp"):
    POLICIES[f"augmented_{model}"] = f"{POLICIES[model]} with Corruption Augmentation"


def policy_label(identifier):
    family, _, setting = identifier.partition("/")
    name = POLICIES[family]
    if not setting:
        return name
    if setting.isdecimal():
        detail = f"cap {setting}"
    elif setting == "source":
        detail = "source only"
    elif setting == "block":
        detail = "block recalibration"
    elif setting.startswith("cut"):
        detail = f"cut {setting[3:]}"
    elif family == "final_dual":
        fall, activity = setting.split("_")
        detail = f"fall cut {fall[1:]}, activity cut {activity[1:]}"
    elif family == "C":
        mode = setting.rstrip("0123456789")
        mode_label = {"active": "active queries", "uniform": "uniform queries",
                      "frozen_gate": "frozen gate"}[mode]
        detail = f"{mode_label}, cap {setting[len(mode):]}"
    else:
        raise ValueError(f"Unrecognized policy setting: {identifier}")
    return f"{name} ({detail})"


def labeled_weights(weights):
    return {policy_label(key): value for key, value in weights.items()}


def export_tables(source, output):
    output.mkdir(parents=True, exist_ok=True)
    for filename in TABLES:
        with (source / filename).open(newline="", encoding="utf-8") as stream:
            reader = csv.DictReader(stream)
            fields, rows = reader.fieldnames, list(reader)
        for row in rows:
            for key in ("policy", "control"):
                if key in row:
                    row[key] = policy_label(row[key])
            if "comparison" in row:
                first, second = row["comparison"].split(" minus ")
                row["comparison"] = f"{policy_label(first)} minus {policy_label(second)}"
            for key in ("weights", "retrospective_weights"):
                if key in row and row[key]:
                    row[key] = json.dumps(labeled_weights(json.loads(row[key])))
        with (output / filename).open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)


def label_report(data):
    if isinstance(data, list):
        return [label_report(item) for item in data]
    if isinstance(data, dict):
        return {
            policy_label(key) if key.partition("/")[0] in POLICIES else key: label_report(value)
            for key, value in data.items()
        }
    return data


def export_report(source, destination):
    report = label_report(json.loads(source.read_text(encoding="utf-8")))
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    from scripts.run_showdown import check_seal
    from scripts.showdown_ranked_diagnostic import write_diagnostic
    from scripts.showdown_statistics import analyze

    check_seal(SEALED)
    with tempfile.TemporaryDirectory(prefix="shiftproof-tables-") as tmp:
        stage = Path(tmp)
        for filename in ("development_mixtures.json", "sealed.jsonl.gz"):
            shutil.copyfile(SEALED / filename, stage / filename)
        analyze(stage)
        write_diagnostic(stage / "sealed.jsonl.gz", stage / "target_ranked_diagnostic.csv")
        export_tables(stage, PUBLIC_TABLES)
    for src, dest in (("confirmation.json", "study_summary.json"),
                      ("joint_diagnostics.json", "joint_summary.json")):
        export_report(EXTENDED / src, EXTENDED / dest)


if __name__ == "__main__":
    main()
