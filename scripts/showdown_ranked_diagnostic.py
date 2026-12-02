#!/usr/bin/env python3
"""Retrospective within-room ranking of the archived binary fall scores."""
import argparse
import csv
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.showdown_rooms import PRIMARY
from scripts.run_showdown import load_rows, unpack


def write_diagnostic(ledger, output):
    rows = load_rows(ledger)
    with output.open('w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(('arm', 'top_available_percent', 'windows', 'selected',
                         'true_falls', 'detected_falls', 'false_falls', 'nonfalls'))
        for arm in (*PRIMARY, 'low_prior'):
            rooms = [r for r in rows if r['arm'] == arm]
            if not rooms:
                raise ValueError('missing diagnostic arm ' + arm)
            ranked = []
            for room in rooms:
                truth = unpack(room['y'])
                available = [r for r in room['rows'] if r['available']]
                available.sort(key=lambda r: (-r['fall_score'], r['window']))
                ranked.append((truth, [r['window'] for r in available]))
            windows = sum(len(truth) for truth, _ in ranked)
            falls = sum(int((truth == 3).sum()) for truth, _ in ranked)
            for percent in (0, 1, 2, 5, 10, 20, 40, 60, 80, 100):
                selected = hits = 0
                for truth, order in ranked:
                    take = (len(order) * percent + 99) // 100
                    hits += int((truth[order[:take]] == 3).sum())
                    selected += take
                writer.writerow((arm, percent, windows, selected, falls, hits,
                                 selected - hits, windows - falls))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ledger', type=Path, default=ROOT/'results/showdown/sealed.jsonl.gz')
    parser.add_argument('--output', type=Path, default=ROOT/'results/showdown/target_ranked_diagnostic.csv')
    args = parser.parse_args()
    write_diagnostic(args.ledger, args.output)
