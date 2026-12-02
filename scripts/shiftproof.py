#!/usr/bin/env python3
"""Run a ShiftProof-CSI study, reproduce receiver evidence, or regenerate reports."""

import argparse
import os
from pathlib import Path
import runpy
import subprocess
import sys

SCRIPTS = Path(__file__).resolve().parent
COMMANDS = {
    "study": ("run_champion.py", "develop, confirm, or replay the Extended Care-Event Study"),
    "replay-receiver": ("replay_champion.py", "replay signed packets through the compact C11 receiver"),
    "build-esp32s3": ("build_champion.py", "link the ESP32-S3 firmware and verify its objects"),
    "tables": ("public_results.py", "regenerate the public result tables"),
    "figures": (None, "regenerate the six vector figures"),
}


def run(script, *args):
    return subprocess.call([sys.executable, str(SCRIPTS / script), *args], cwd=SCRIPTS.parent)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    for name, (script, description) in COMMANDS.items():
        subparsers.add_parser(name, help=description, add_help=script is None)
    args, forwarded = parser.parse_known_args()
    script = COMMANDS[args.command][0]
    if args.command in ("tables", "figures") and forwarded:
        parser.error(f"unexpected arguments for {args.command}: {' '.join(forwarded)}")
    if script:
        os.chdir(SCRIPTS.parent)
        sys.path.insert(0, str(SCRIPTS.parent))
        sys.argv = [f"shiftproof.py {args.command}", *forwarded]
        runpy.run_module(f"scripts.{Path(script).stem}", run_name="__main__")
        return 0
    for plotter in ("make_figures.py", "plot_feature_physics.py", "plot_showdown.py"):
        if status := run(plotter):
            return status
    return 0


if __name__ == "__main__":
    sys.exit(main())
