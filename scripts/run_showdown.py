#!/usr/bin/env python3
"""Development, prospective hash seal, and integer-packet sealed confirmation."""
import argparse
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import sys

for name in ('OPENBLAS_NUM_THREADS','VECLIB_MAXIMUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS'):
    os.environ[name] = '1'
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import numpy as np
from experiments.showdown_rooms import ARMS, CAPS, CAL, DEV, FIT, PRIMARY, SEALED, geometry, recording
from experiments.showdown_source import train
from experiments.showdown_controls import Controls
from experiments.final_controller import run_session
from scripts.finalist_features import sequence_features


def serialized(obj):
    def cast(item):
        if isinstance(item, np.ndarray):
            return item.tolist()
        if isinstance(item, np.generic):
            return item.item()
        raise TypeError(type(item))
    return json.dumps(obj, sort_keys=True, separators=(',', ':'), default=cast, allow_nan=False)


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def seal_inputs():
    files = ['scripts/validate_source_policy.py','scripts/run_showdown.py','scripts/showdown_statistics.py','scripts/finalist_features.py',
             'scripts/rf_reference.py','experiments/baselines.py','experiments/controller.py',
             'experiments/simulator.py','experiments/boosted_heads.py','experiments/showdown_rooms.py',
             'experiments/showdown_source.py','experiments/showdown_controls.py','experiments/final_controller.py',
             'native/final_model.h','native/finalist_features.c','native/finalist_features.h',
             'native/final_controller.c','native/final_controller.h']
    files += [str(p.relative_to(ROOT)) for p in (ROOT/'experiments/incumbents').rglob('*')
              if p.suffix in ('.py','.c','.h')]
    return {f:digest(ROOT/f) for f in sorted(files)}


def pack(arr):
    return ''.join('XAB0123'[int(v)+3] for v in arr)  # -2 = A, -1 = B, 0..3 = themselves


def unpack(s):
    return np.array(['XAB0123'.index(ch)-3 for ch in s])


def predictions(ms, controls, seed, arm):
    sample = recording(seed, arm)
    x = sequence_features(sample.h).astype(np.float32)
    primary = arm in PRIMARY + ('low_prior',)
    pts = controls.run(sample.h, x, sample.y) if primary else {}
    # PRNG streams for exploration and retrospective selection, independently
    # keyed from RF/label generators. Same uniforms across policy ablations.
    active_seed, audit_seed = (int(np.random.default_rng([seed, key]).integers(1, 2**32))
                               for key in (919, 2651))
    records = {}
    def run(name, model, cap, obs=x, **kwargs):
        rows, receipts, audits = run_session(model, obs, sample.y, cap=cap, seed=active_seed,
                                            audit_seed=audit_seed, **kwargs)
        pts[name] = ([r['raw'] for r in rows], [r['public'] for r in rows],
                     [r['issue_window'] for r in receipts])
        if name == 'B+/8':
            records.update(rows=rows, receipts=receipts, audits=audits)
    for cap in CAPS if primary else (8,):
        run(f'B+/{cap}', ms['all'], cap)
        if primary:
            for q in ('timed','uniform'):
                run(f'query_{q}/{cap}',ms['all'],cap,query=q)
    for key,m in ms.items():
        if key != 'all':
            if key=='mean_pool':
                run(key,m,8,obs=sequence_features(sample.h,pooling='mean'))
            else:
                run(key,m,8)
    run('frozen_same', ms['all'],8,align=False)
    run('block_alignment', ms['all'],8,align='block')
    run('no_fall_head', ms['all'],8,fall_head=False)
    run('no_queries', ms['all'],0,query='none')
    if primary:
        run('frozen_calibrated',ms['all'],0,query='none',align=False)
    raw_iq = np.stack((sample.h.imag,sample.h.real),axis=-1).astype(np.int8)
    room = geometry(seed)
    return dict(seed=seed,arm=arm,y=pack(sample.y),kind=sample.kinds.tolist(),
                onset=[float(v) if np.isfinite(v) else None for v in sample.onset],
                shape=room.size,tx=room.tx,rx=room.rx,iq_sha256=hashlib.sha256(raw_iq.tobytes()).hexdigest(),
                points={k:[pack(f),pack(p),t] for k,(f,p,t) in pts.items()},**records)


def write_ledger(path, ms, controls, seeds, arms):
    tmp = path.with_suffix('.partial')
    with tmp.open('wb') as handle, gzip.GzipFile(filename='', mode='wb', fileobj=handle, mtime=0) as gz:
        for seed in seeds:
            for arm in arms:
                gz.write((serialized(predictions(ms, controls, seed, arm))+'\n').encode())
            print('replayed room',seed,flush=True)
    tmp.replace(path)


def load_rows(path):
    with gzip.open(path, 'rt') as fp:
        return [json.loads(line) for line in fp]


def archived_source_matches(expected):
    historic = ROOT/'results/showdown/protocol/run_showdown.py.txt'
    inputs = seal_inputs()
    if not historic.exists():
        return False
    inputs['scripts/run_showdown.py'] = digest(historic)
    if expected != inputs:
        return False
    # Check the actual evaluator used by replay against the archived source
    # after reversing the narrowly scoped launcher changes.
    source = Path(__file__).read_text()
    start = source.index('def archived_source_matches(')
    end = source.index('\ndef check_seal(out):', start) + 1
    source = (source[:start]+source[end:]).replace(
        "        if not archived_source_matches(seal['code_sha256']):\n"
        "            raise ValueError('A sealed source changed; reserve fresh IDs for new confirmation.')",
        "        raise ValueError('A sealed source changed; keep this cohort as development and reserve fresh IDs for a new confirmation.')")
    return source.replace("ms['all'].header(out/'final_model.h')",
                          "ms['all'].header(ROOT/'native/final_model.h')") == historic.read_text()


def check_seal(out):
    seal = json.loads((out/'seal.json').read_text())
    if seal['code_sha256'] != seal_inputs():
        if not archived_source_matches(seal['code_sha256']):
            raise ValueError('A sealed source changed; reserve fresh IDs for new confirmation.')
    for k,v in seal['artifacts'].items():
        if digest(out/k) != v:
            raise ValueError('Sealed artifact changed: '+k)
    return seal


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('stage',choices=('develop','confirm','replay','analyze'))
    ap.add_argument('--output',type=Path,default=ROOT/'results/showdown')
    ap.add_argument('--full',action='store_true')
    args = ap.parse_args()
    from scripts.showdown_statistics import analyze, dev_mixtures
    out=args.output
    out.mkdir(exist_ok=True,parents=True)
    if args.stage != 'develop':
        check_seal(out)
    if args.stage == 'analyze':
        analyze(out)
        return
    ms,data,noisy=train()
    model_json=serialized(ms['all'].to_dict())+'\n'
    if args.stage == 'develop':
        if (out/'seal.json').exists():
            raise ValueError('Choose a fresh --output directory for a new development run')
        (out/'model.json').write_text(model_json)
        ms['all'].header(out/'final_model.h')
    elif model_json != (out/'model.json').read_text():
        raise ValueError('Source refit differs from frozen source model')
    ctrl=Controls(*data, ms['all'], noisy)
    del data, noisy
    if args.stage=='develop':
        before=seal_inputs()
        write_ledger(out/'development.jsonl.gz', ms,ctrl,DEV, PRIMARY+('low_prior',))
        mix=dev_mixtures(load_rows(out/'development.jsonl.gz'))
        (out/'development_mixtures.json').write_text(serialized(mix)+'\n')
        seal=dict(protocol='Ordered integer LLTF, disjoint room/person/device seeds. No uncharged warmup.',
                  fit=FIT,calibration=CAL,development=DEV,confirmation=SEALED,arms=ARMS,caps=CAPS,
                  clock='4 Hz; 32 slots per decision; one staged event per fall clip; deadline onset + 8 s',
                  primary_cap=8,primary_arms=PRIMARY,bootstrap_draws=2048,
                  family='4 prespecified primary arm x outcome contrasts; Bonferroni percentile intervals',
                  ceilings='correct/all under Q,W; fall recall under Q,W,nonfall fall alarm probability',
                  milestones=dict(coverage=.5,pooled_accuracy=.8,recall=.5,far=.02,queries=8,service_gap=.05),
                  artifacts={f:digest(out/f) for f in ('model.json','development.jsonl.gz','development_mixtures.json')},
                  code_sha256=seal_inputs(),numpy=np.__version__)
        if seal['code_sha256'] != before:
            raise RuntimeError('Implementation changed during development; rerun before confirming')
        (out/'seal.json').write_text(json.dumps(seal,indent=2)+'\n')
        print('Frozen before confirmation:',digest(out/'seal.json'))
    elif args.stage=='confirm':
        write_ledger(out/'sealed.jsonl.gz',ms,ctrl,SEALED,ARMS)
        check_seal(out)
        analyze(out)
    else:
        original={(r['seed'],r['arm']):r for r in load_rows(out/'sealed.jsonl.gz')}
        selected=SEALED if args.full else SEALED[:1]
        for seed in selected:
            for arm in ARMS:
                r=predictions(ms,ctrl,seed,arm)
                if serialized(r)!=serialized(original[seed,arm]):
                    raise ValueError(f'raw replay mismatch in {seed}/{arm}')
        print(f'Exact byte-stream digest and all causal decisions matched in {len(selected)*len(ARMS)} sessions')

if __name__=='__main__':
    main()
