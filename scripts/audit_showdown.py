"""Independent inventory, gate accounting, sealed replay and linked-image checks."""
import gzip
import hashlib
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.audit_all import ensure, read_json, run, sha, compare_rows, read_table
from scripts.public_results import PUBLIC_TABLES, TABLES, export_tables
from scripts.run_showdown import check_seal, load_rows, unpack, serialized
from experiments.showdown_rooms import ARMS,DELAY,DEV,FIT,CAL,SEALED,PRIMARY

OUT=ROOT/'results/showdown'
NATIVE=ROOT/'results/deployment'


def ledgers(tmp):
    import numpy as np
    seal=check_seal(OUT)
    splits=[set(i) for i in (CAL,FIT,DEV,SEALED,range(23500,23512))]
    ensure(sum(map(len,splits))==len(set.union(*splits)), 'room split overlaps')
    n=issued=0
    for split,seeds,arms in [('development',DEV,PRIMARY+('low_prior',)),('sealed',SEALED,ARMS)]:
        rows=load_rows(OUT/(split+'.jsonl.gz'))
        ensure([(r['seed'],r['arm']) for r in rows]==[(s,a) for s in seeds for a in arms], 'room inventory')
        for r in rows:
            points=r['points']; y=unpack(r['y'])
            ensure(len(y)==len(r['rows'])==len(r['onset'])==64 and
                   re.fullmatch(r'[0-9a-f]{64}',r['iq_sha256']), 'clock or packet digest')
            ensure(all(0<=onset<=8 if label==3 else onset is None for label,onset in zip(y,r['onset'])),
                   'events must start inside the report to meet the onset + 8 s deadline')
            for name,(raw,pub,tickets) in points.items():
                ensure(len(raw)==len(pub)==64 and all(0<=t<=64 for t in tickets), 'window or ticket clock')
                if name.startswith(('B+/','query_timed/','query_uniform/')):
                    ensure(len(tickets)<=int(name.split('/')[1]),'session query cap')
            if r['arm'] in PRIMARY+('low_prior',):
                for name in ['A/block','B/block','C/active24','C/frozen_gate24','D/block','final_frozen/cut5',
                             'final_selftrain/cut5','c_frozen/cut5','abstain','final_dual/f1_a4','fall_only/cut3']:
                    ensure(name in points,'missing frontier policy '+name)
            raw,pub,issue=points['B+/8']
            receipts, audit=r['receipts'],r['audits'][0]
            ensure(0<=len(receipts)==len(issue)<=8,'hard query limit')
            ensure(unpack(raw).tolist()==[i['raw'] for i in r['rows']] and
                   unpack(pub).tolist()==[i['public'] for i in r['rows']], 'gate trace')
            ensure([q['id'] for q in receipts]==list(range(1,len(receipts)+1)),'ticket identities')
            for q in receipts:
                ensure(q['due_window']==q['issue_window']+DELAY and 0<q['probability']<=1,'delayed ticket support')
                ensure(not q['answered'] or q['label']==y[q['window']],'paid answer')
                ensure(q['issue_window']==(q['window'] if q['kind']==1 else 64),'issue clock')
            audits=[q for q in receipts if q['kind']==2]
            ensure(audit['drawn']==len(audits)<=2 and audit['population']==int((unpack(pub)>=0).sum()),
                   'retrospective population')
            ensure(len({q['window'] for q in audits})==len(audits) and
                   all(unpack(pub)[q['window']]>=0 for q in audits),'audit eligibility')
            for i,ev in enumerate(r['rows']):
                ensure(ev['window']==i and ev['queries']==sum(t<=i for t in issue),'issuance ledger')
                ensure(ev['public']==-2 if not ev['available'] else True,'unavailable release')
            issued+=len(receipts); n+=1
    # Recompute source-frozen mixtures, final LP, paired bootstrap CIs and counts.
    from scripts.showdown_statistics import analyze,dev_mixtures
    from scripts.showdown_ranked_diagnostic import write_diagnostic
    expected=dev_mixtures(load_rows(OUT/'development.jsonl.gz'))
    ensure(serialized(expected)==serialized(read_json(OUT/'development_mixtures.json')),'development mixtures')
    stage=tmp/'stats'; stage.mkdir()
    for f in ('development_mixtures.json','sealed.jsonl.gz'):
        (stage/f).symlink_to(OUT/f)
    analyze(stage)
    write_diagnostic(stage/'sealed.jsonl.gz',stage/'target_ranked_diagnostic.csv')
    labeled=tmp/'public_tables'
    export_tables(stage,labeled)
    for f in TABLES:
        compare_rows(read_table(labeled/f),read_table(PUBLIC_TABLES/f),f)
    return dict(sessions=n,window_decisions_checked=n*64,primary_policy_paid_tickets=issued,
                seal=sha(OUT/'seal.json'),sealed_ledger=sha(OUT/'sealed.jsonl.gz'),cohorts=seal['primary_arms'])


def image_check(tmp, build=None):
    report=read_json(NATIVE/'esp32s3.json')
    ensure(report['linked'] and report['idf']=='v5.4.4' and report['target']=='esp32s3','SDK image')
    for name,digest in report['source_sha256'].items():
        ensure(sha(ROOT/name)==digest,'stale linked source '+name)
    ensure(not report['board_execution'] and all(report[k] is None for k in (
        'physical_latency_us','physical_energy_j','physical_stack_high_water_bytes',
        'physical_packet_loss','original_ht20_capture')), 'physical evidence scope')
    for item in report['flash_images'].values():
        p=NATIVE/item['file']
        ensure(p.stat().st_size==item['bytes'] and sha(p)==item['sha256'],'flash image digest')
    blob=(NATIVE/'b_finalist_s3.bin').read_bytes()
    ensure(blob[0]==0xe9 and int.from_bytes(blob[12:14],'little')==9 and blob[23]==1 and
           hashlib.sha256(blob[:-32]).digest()==blob[-32:],'S3 chip ID or appended image digest')
    ensure(sha(ROOT/'native/final_model.h')==report['model_header_sha256'],'unsealed flash model')
    # Compile the exact inference struct on this little-endian host and find
    # its byte payload in a loadable app image. This catches stale final links.
    probe=tmp/'model_probe.c'
    probe.write_text('#include <stdio.h>\n#include "final_model.h"\nint main(void){return fwrite(&bf_source_model,1,sizeof(bf_source_model),stdout)!=sizeof(bf_source_model);}\n')
    exe=tmp/'model_probe'
    subprocess.run(['cc','-std=c11','-I',ROOT/'native',probe,'-o',exe],check=True)
    binary=subprocess.check_output([exe])
    ensure(len(binary)==report['model_flash_bytes'] and blob.count(binary)==1,'actual model in S3 app')
    linkmap=gzip.decompress((NATIVE/'b_finalist_s3.map.gz').read_bytes())
    ensure(hashlib.sha256(linkmap).hexdigest()==report['map_sha256'],'linker map digest')
    for sym in ('bf_reply','bf_offer','bf_take','bf_decode','bf_push','bf_step','on_csi','app_main'):
        ensure(sym.encode() in linkmap and report['linked_required_symbols'][sym]>0,'missing linked '+sym)
    ram=report['total_project_static_ram_bytes']+report['application_stack_reservation_bytes']
    ensure(ram<16*1024 and not report['external_core_allocator_imports'],'worker RAM and allocator imports')
    strict_objects=[]
    if build:
        from scripts.build_final_receiver import CORE, archive
        commands=read_json(build/'compile_commands.json')
        for name in CORE:
            source=ROOT/'native'/f'{name}.c'
            entry,= (e for e in commands if Path(e['file']).resolve()==source)
            argv=shlex.split(entry['command'])
            standards=[arg for arg in argv if arg.startswith('-std=')]
            ensure(standards and standards[-1]=='-std=c11' and '-Werror' in argv,
                   f'missing strict C11 compile flags for {name}')
            index=argv.index('-o')+1
            directory=Path(entry['directory'])
            original=directory/argv[index]
            rebuilt=tmp/original.name
            argv[index]=str(rebuilt)
            subprocess.run(argv,cwd=directory,check=True)
            ensure(sha(rebuilt)==sha(original) and rebuilt.with_suffix('.su').read_bytes()==
                   original.with_suffix('.su').read_bytes(), f'target object or frame changed for {name}')
            strict_objects.append(name)
        rearchived=tmp/'idf'
        archive(build,rearchived)
        ensure(read_json(rearchived/'esp32s3.json')==report,'linked resource accounting differs')
    return dict(image_bytes=len(blob),model_bytes_found_in_image=len(binary),worker_bytes_including_reserved_stack=ram,
                physical_board=False,target_c11_objects_recompiled=strict_objects)


def fixtures(tmp):
    for script,record in [('check_finalist_features','feature_checks'),('check_final_controller','controller_checks')]:
        path=tmp/(record+'.json')
        args=['--model',OUT/'model.json'] if script.endswith('controller') else []
        run('scripts/'+script+'.py',*args,'--output',path)
        ensure(read_json(path)==read_json(ROOT/f'results/finalist/{record}.json'),'stale '+record)
    src=tmp/'source_validation.json'
    run('scripts/validate_source_policy.py','--output',src)
    ensure(read_json(src)==read_json(ROOT/'results/finalist/source_validation.json'),'source policy validation')
    pair=ROOT/'tests/fixtures/generated_ht20_pair'
    checked=subprocess.check_output([sys.executable,'scripts/verify_ht20_pair.py','--payload',pair/'payload.bin','--row',pair/'row.csv'],cwd=ROOT)
    ensure(json.loads(checked)==read_json(NATIVE/'generated_pair.json'),'payload/CSI_DATA pair')
    return 'Feature, RF witness, delayed transition, prefix permutation, source gate and signed-tone fixture matched'


def live_replay(tmp):
    p=tmp/'worker.json'
    ledger=OUT/'sealed.jsonl.gz'
    run('scripts/replay_final_receiver.py','--seed',25000,'--sealed-ledger',ledger,'--out',p)
    new=read_json(p); pub=read_json(NATIVE/'sealed_worker_replay.json')
    ensure(new['sealed_ledger_sha256']==pub['sealed_ledger_sha256']==sha(ledger),'receiver ledger binding')
    keys=('arm','seed','slots','packets','erasures','equal_public_forced_and_controller_transitions',
          'matching_paid_replies','direct_production_allocator_calls')
    ensure(len(pub['sessions'])==len(new['sessions'])==3 and new['queue_tests']==pub['queue_tests'],'parity sessions')
    for a,b in zip(new['sessions'],pub['sessions']):
        ensure(all(a[k]==b[k] for k in keys),'archived worker transitions')
        ensure(a['seed']==25000 and a['slots']==2048 and a['equal_public_forced_and_controller_transitions']==64 and
               a['direct_production_allocator_calls']==0,'C/Python full path')
    return dict(sealed_decisions=192,slots=sum(r['slots'] for r in new['sessions']),
                paid_replies=sum(r['matching_paid_replies'] for r in new['sessions']))
