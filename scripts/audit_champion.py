"""Check the compact receiver's source seal, replay trace and linked release."""
import gzip
import math
from pathlib import Path
import subprocess

import numpy as np

from scripts.audit_all import ROOT, ensure, read_json, run, sha
from scripts.public_results import label_report
from scripts.run_champion import ARMS, CONFIRM, DEV, SOURCE_TEST, ledger, metrics, sources, summarize
from scripts.run_showdown import unpack

OUT=ROOT/'results/champion'


def fresh():
    seal=read_json(OUT/'seal.json')
    confirmation=read_json(OUT/'confirmation.json')
    ensure(seal['source']==sources(),'fresh study source changed')
    for f,d in seal['frozen'].items():
        ensure(sha(OUT/f)==d,f'fresh study frozen file {f}')
    ensure(sha(ROOT/'results/showdown/model.json')==seal['inherited_model_sha256'],'frozen comparator model')
    ensure(confirmation['seal']==sha(OUT/'seal.json'),'fresh seal hash')
    ensure(confirmation['ledger']==sha(OUT/'confirmation.jsonl.gz'),'fresh outcome hash')
    confirmation_rows=ledger(OUT/'confirmation.jsonl.gz')
    ensure({(r['seed'],r['arm']) for r in confirmation_rows}==
           {(s,a) for s in CONFIRM for a in ARMS} and len(confirmation_rows)==len(CONFIRM)*len(ARMS),
           'fresh arm / room inventory')
    groups=('fit','correctness','threshold','source_test','dev','confirmation')
    seen=set()
    for split in groups:
        q=set(seal[split])
        ensure(q.isdisjoint(seen),f'split overlaps {split}')
        seen.update(q)
    for filename,seeds in (('development.jsonl.gz',DEV),('source_test.jsonl.gz',SOURCE_TEST)):
        ensure({r['seed'] for r in ledger(OUT/filename)}==set(seeds),f'seeds for {filename}')
    for row in confirmation_rows:
        if row['arm'] in ARMS[:2]:
            primary=row['primary']
            ensure(primary['public']==row['public']['champion/8'],'primary ledger mismatch')
            truth=unpack(row['truth'])
            for name,public in row['public'].items():
                count=row['points'][name]
                ensured=metrics(truth,unpack(public),range(count[2]))
                ensure(ensured==count,f'fresh count {row["seed"]} {name}')
            ensure(len(primary['req'])==row['points']['champion/8'][2]<=8,'all tickets are paid')
            req={k[0]:k for k in primary['req']}
            for ident,win,when,_y,_adjudged,status in primary['receipts']:
                ensure(req[ident][1]==win and when>=req[ident][3]+3 and 0<=status<=8,'receipt order')
            for variant in row['hidden'].values():
                ensure(variant['public'][:35]==primary['public'][:35] and
                       variant['state'][:35]==primary['state'][:35],'future label in causal prefix')
        else:
            for policy in row['events'].values():
                ensure(policy['occupied_slots']+policy['empty_slots']==2048,'continuous exposure')
                ensure(policy['events']==len(row['fall_onsets'])==policy['hits']+policy['misses'],'event exhaustion')
                ensure(len(policy['alert_clocks'])==policy['hits']+policy['unmatched_empty']+
                       policy['unmatched_occupied'],'alert matching')
                ensure(all(0<d<=8 for d in policy['delays_s']),'late match')
    regenerated=summarize(confirmation_rows,read_json(OUT/'mixtures.json'))
    ensure(regenerated==confirmation['summary'],'fresh outcome and frontier replay')
    for source, public in ((confirmation,'study_summary.json'),
                           (read_json(OUT/'joint_diagnostics.json'),'joint_summary.json')):
        ensure(label_report(source)==read_json(OUT/public),f'public report {public}')
    return dict(rooms=len(CONFIRM),sessions=len(confirmation_rows),paired_replay='ledger recount and LP',
                seal=confirmation['seal'])


def historical(tmp):
    report=OUT/'parity.json'
    archived=read_json(report)
    expected_trace_hash=archived.pop('trace_gzip_sha256')
    ensure(sha(OUT/'historical_trace.bin.gz')==expected_trace_hash,'full portable trace digest')
    path=tmp/'champion_parity.json'
    run('scripts/replay_champion.py','--output',path)
    regenerated=read_json(path)
    # Runtime environment versions are reported separately from the trace.
    for key in ('python','numpy','compilers','host'):
        regenerated.pop(key)
        archived.pop(key)
    ensure(regenerated==archived,'canonical host replays differ')
    ensure(archived['windows']==27648 and archived['sessions']==432 and
           archived['active_replies']+archived['audit_replies']==3295,'historical replay inventory')
    ensure(not archived['bit_exact_score_mismatches'] and not archived['bit_exact_decision_or_state_mismatches'] and
           not archived['changed_raw_from_archive'] and not archived['changed_public_from_archive'],
           'historical preservation')
    cross=read_json(OUT/'host_architecture_parity.json')
    ensure(cross['windows']==archived['windows'] and cross['sessions']==archived['sessions'] and
           cross['outputs']['arm64']==cross['outputs']['x86_64'],'standalone cross-architecture receipt')
    return dict(windows=archived['windows'],score_mismatches=0,state_mismatches=0,
                archive_decision_changes=0,target_executed=False)


def edge_cases(tmp):
    portable=ROOT/'native/champion'
    exe=tmp/'champion_checks'
    subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-ffp-contract=off','-fno-fast-math',
                    '-I',ROOT/'native','-I',portable,'-I',OUT,ROOT/'tests/champion_checks.c',
                    *(portable/f'{n}.c' for n in ('arithmetic','dsp','scoring','policy','serial')),'-o',exe],check=True)
    subprocess.run([exe],check=True)
    visibility=tmp/'visibility.json'
    run('scripts/champion_visibility.py','--output',visibility)
    a,b=(read_json(p) for p in (visibility,OUT/'visibility.json'))
    ensure(a['scope']==b['scope'] and np.allclose(a['motion_axes'],b['motion_axes']) and
           a['one_specular_path_projected_norm']<1.e-10,'projected visibility null')
    for r,s in zip(a['placements'],b['placements']):
        ensure(r['reflector_m']==s['reflector_m'] and np.allclose(r['one_link_sv'],s['one_link_sv']) and
               np.allclose(r['two_views_sv'],s['two_views_sv']) and math.isclose(r['tangent_norm'],0.,abs_tol=1.e-10),
               'projected visibility geometry')
    return 'all caps, epoch wrap, bounded parser, receipt freshness, subspace and signed-mask witnesses'


def target():
    directory=OUT/'deployment'
    report=read_json(directory/'esp32s3.json')
    repeat=read_json(directory/'repeat_build.json')
    ensure(report['linked'] and report['idf']=='v5.4.4' and report['target']=='ESP32-S3','fresh target build')
    total=report['project_static_bytes']+report['main_task_stack_reserved_bytes']
    ensure(total==report['project_charged_bytes']<=8192,'compact RAM budget')
    ensure(not report['board_execution'] and not repeat['running_target_parity'],'target evidence scope')
    for name,digest in report['source_sha256'].items():
        ensure(sha(ROOT/name)==digest,f'fresh target source {name}')
    for name,digest in report['model_sha256'].items():
        ensure(sha(OUT/name)==digest,f'fresh target model {name}')
    for offset,entry in report['images'].items():
        ensure(sha(directory/entry['file'])==entry['sha256']==repeat['identical_flash_images'][offset] and
               (directory/entry['file']).stat().st_size==entry['bytes'],'repeat linked image')
    for name,entry in report['main_object_and_core'].items():
        ensure(entry['identical_recompile'] and repeat['identical_component_objects'][name]==entry['object_sha256'],
               'repeat native target object')
    import hashlib
    data=gzip.decompress((directory/'shiftproof_champion_s3.map.gz').read_bytes())
    ensure(hashlib.sha256(data).hexdigest()==report['map_sha256'],'fresh target map')
    return dict(project_charged_bytes=total,objects=len(report['main_object_and_core']),
                byte_identical_images=len(report['images']),target_executed=False)
