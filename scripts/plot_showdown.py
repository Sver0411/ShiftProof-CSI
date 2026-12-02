#!/usr/bin/env python3
"""Render the operating-point and stress figures for the Sealed Multi-Room Evaluation."""
from pathlib import Path
import gzip
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.make_figures import GRAY, INK, ORANGE, TEAL, plt, rows, save
from scripts.public_results import PUBLIC_TABLES, SEALED, policy_label
from matplotlib.ticker import PercentFormatter
import numpy as np

ASSETS = ROOT / 'assets'
CAPS = (0, 1, 2, 4, 8, 24)


def frontier():
    source = PUBLIC_TABLES / 'frontier.csv'
    points = {(row['arm'], row['endpoint'], int(row['cap'])): row for row in rows(source)}
    summary = PUBLIC_TABLES / 'summary.csv'
    totals = {(row['arm'],row['policy']):row for row in rows(summary)}
    fig, axes = plt.subplots(2, 2, figsize=(10.8, 6.9), sharex=True, sharey=True)
    fig.subplots_adjust(left=.09, right=.98, top=.90, bottom=.25, hspace=.38, wspace=.16)
    fig.suptitle('Sealed Multi-Room Evaluation  •  24 simulated rooms per arm', y=.99, x=.09, ha='left')
    for column, (arm, title) in enumerate((('cross_room', 'Cross-room'), ('care_events', 'Care events'))):
        paid=totals[arm,policy_label('B+/8')]
        frozen=totals[arm,policy_label('final_frozen/cut4')]
        zero=totals[arm,policy_label('B+/0')]
        for ri, (endpoint, label, numerator, denominator) in enumerate((
                ('service', 'Correct / all', 'correct','windows'),
                ('fall', 'Public fall recall', 'fall_hit','true_fall'))):
            ax = axes[ri, column]
            data = [points[arm, endpoint, cap] for cap in CAPS]
            x = np.arange(len(data))
            ax.plot(x, [float(row['candidate']) for row in data], 'o-', color=TEAL, label='Aligned ordered features')
            ax.plot(x, [float(row['envelope']) for row in data], 's--', color=ORANGE,
                    label='Retrospective causal envelope')
            feasible = [i for i, row in enumerate(data) if row['frozen_dev_mix_feasible'] == '1']
            ax.scatter(feasible, [float(data[i]['frozen_dev_mix_value']) for i in feasible],
                       marker='D', s=38, facecolors='white', edgecolors=GRAY, zorder=3,
                       label='Feasible development mixture')
            ax.scatter(0,int(frozen[numerator])/int(frozen[denominator]),marker='*',s=118,
                       color='#443473',zorder=5,label='Frozen gate, cut 4')
            ax.axvspan(3.83, 4.17, color='#e7efed', zorder=0)
            ax.set(ylim=(0, .76), title=f'{title}  ·  {label}', xticks=x, xticklabels=CAPS)
            ax.yaxis.set_major_formatter(PercentFormatter(1))
            ax.grid(axis='y', color='#e1e8e7')
            ax.text(.03,.045,f"0: {zero[numerator]}/{zero[denominator]}   8: {paid[numerator]}/{paid[denominator]}   "
                    f"cut 4: {frozen[numerator]}/{frozen[denominator]}",
                    transform=ax.transAxes,fontsize=8)
            ax.text(.97,.92,f"Cap 8 gap {100*float(data[4]['gap']):+.2f} pp",
                    transform=ax.transAxes,ha='right',va='top',fontsize=8)
            if ri:
                ax.set_xlabel('Ticket cap per 64 windows')
        x0=.09 if column==0 else .55
        fig.text(x0,.125,f"{title}: cap 8 spent {paid['paid']}/{24*8}; false falls "
                 f"{paid['false_fall']}/{paid['nonfall']}.",fontsize=9)
        fig.text(x0,.092,f"Frozen gate at cut 4 spent 0, with {frozen['false_fall']}/{frozen['nonfall']} false falls.",fontsize=9)
    fig.legend(*axes[0, 0].get_legend_handles_labels(), loc='lower center', ncol=4, fontsize=8)
    save(fig, ASSETS/'sealed_frontier.svg', 'Sealed Multi-Room Evaluation and matched causal envelopes',
         'Simulated signed LLTF from rooms 25000–25023. Source-fit cut 4 and development-frozen mixtures. '
         'The x-axis is allowed cap. The caption lists paid requests. Service matches issued queries and wrong releases. '
         'Fall recall also matches nonfall FAR. Retrospective mixture weights use confirmation outcomes.',
         {"figure_generator": Path(__file__), "frontier": source, "summary": summary,
          "seal": SEALED/'seal.json'})


def stress():
    source = PUBLIC_TABLES / 'summary.csv'
    data = {r['arm']: r for r in rows(source) if r['policy'] == policy_label('B+/8')}
    labels = {
        'cross_room': 'Cross-room', 'care_events': 'Care events', 'slow_posture': 'Slow lowering',
        'through_wall': 'Through wall', 'two_movers': 'Two movers', 'tangent': 'Tangent direction',
        'altered_reflector': 'Relocated reflector', 'time_reversed': 'Time reversal',
        'abrupt_room': 'Abrupt room switch', 'gradual_drift': 'Gradual reflector drift',
        'snr_0': '0 dB SNR', 'snr_10': '10 dB SNR', 'dropout': 'Packet dropout',
        'tone_outliers': 'Tone contamination', 'packet_impulse': 'Packet impulses',
        'snr_ramp': '20→0 dB SNR ramp', 'combined': 'Combined corruption',
    }
    fig, axes = plt.subplots(1, 3, figsize=(11.4, 7.25), sharey=True)
    fig.subplots_adjust(left=.17, right=.98, top=.88, bottom=.11, wspace=.29)
    fig.suptitle('Multi-room stress tests  •  24 simulated rooms per arm, cap 8',x=.17,y=.98,ha='left')
    y = np.arange(len(labels))
    specs = (('coverage','released','windows','Public coverage',GRAY,.74),
             ('public_fall_recall','fall_hit','true_fall','Public fall recall',TEAL,.65),
             ('fall_far','false_fall','nonfall','Nonfall fall alarms',ORANGE,.105))
    for ax, (metric,num,den,title,color,limit) in zip(axes,specs):
        vals=[data[arm][metric] for arm in labels]
        ax.barh(y,[float(v) if v else 0 for v in vals],color=color,height=.61)
        for i,arm in enumerate(labels):
            row=data[arm]
            v=float(vals[i]) if vals[i] else 0
            text=f"{row[num]}/{row[den]}" if int(row[den]) else 'No falls'
            if int(row[den]) and v==0:
                ax.plot(0,i,'|',color=color,clip_on=False,zorder=3)
            ax.text(limit*.97,i,text,ha='right',va='center',fontsize=7.2,color=INK)
        ax.set(xlim=(0,limit),title=title)
        ax.xaxis.set_major_formatter(PercentFormatter(1,decimals=0))
        ax.grid(axis='x',color='#e1e8e7')
    axes[0].set_yticks(y,list(labels.values()))
    axes[0].invert_yaxis()
    ledger=SEALED/'sealed.jsonl.gz'
    with gzip.open(ledger,'rt') as stream:
        wall=[r for line in stream if (r:=json.loads(line))['arm']=='through_wall']
    available=sum(d['available'] for r in wall for d in r['rows'])
    windows=sum(len(r['rows']) for r in wall)
    fig.text(.17,.058,f"Through wall, {available:,}/{windows:,} windows passed availability and 0/{windows:,} released.",fontsize=8)
    fig.text(.17,.035,'Each row has 1,536 scheduled windows. The all-slow arm has no positive events. '
             'Low prior had 1 hit in 3 staged falls.',fontsize=8)
    save(fig, ASSETS/'sealed_stress.svg', 'Multi-room stress boundaries at cap eight',
         'Signed simulated I/Q from rooms 25000–25023, pooled by arm. '
         'The plotted policy uses frozen source parameters and delayed paid replies. '
         'Zero hits and the absence of fall events are distinct.',
         {"figure_generator": Path(__file__), "summary": source,
          "seal": SEALED/'seal.json', "ledger": ledger})


if __name__ == '__main__':
    frontier()
    stress()
