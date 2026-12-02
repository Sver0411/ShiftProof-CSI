"""Replay the complete inherited seal through the canonical diagnostic policy."""
import argparse
from collections import Counter
import gzip
import hashlib
import json
from pathlib import Path
import platform
import struct
import subprocess
import sys
import tempfile

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from experiments.showdown_rooms import recording
from scripts.champion_runtime import BINS, Runtime, wire_bytes
from scripts.replay_final_receiver import Decision
from scripts.run_showdown import load_rows

OUTPUT=ROOT/'results/champion'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(row, leaves, state):
    d=row.decision
    integers=[getattr(d,key) for key in Decision.ints]
    numbers=[getattr(d,key) for key in Decision.scores]
    ticket=d.ticket
    return (struct.pack('<8i8f6If',*integers,*numbers,d.generation,d.queries,ticket.epoch,
                        ticket.id,ticket.window,ticket.kind,ticket.probability)
            +leaves.tobytes()+state.tobytes())


def seeds(seed):
    return [int(np.random.default_rng([seed,k]).integers(1,2**32)) for k in (919,2651)]


def session(a, b, archive, trace, counters, *, perturb=None, cut=None):
    seed,arm=archive['seed'],archive['arm']
    rec=recording(seed,arm)
    wire,mask=wire_bytes(rec.h)
    occupied=wire.reshape(64,32,64,2)[:,:,BINS]
    assert digest(occupied.tobytes())==archive['iq_sha256']
    if perturb == 'signed_byte':
        assert wire[57,2,30]==1
        wire[57,2,30]=0
    if perturb == 'first_word':
        mask[57,2] &= ~np.uint64(1<<26)
    if perturb == 'selective':
        mask[57,2] &= ~np.uint64((1<<15)|(1<<40)|(1<<3))
    if perturb == 'extremes':
        wire[57,2,::2]=-128
        wire[57,2,1::2]=127
    features=a.features(wire,mask)
    other=b.features(wire,mask)
    assert features.tobytes()==other.tobytes(), (seed,arm,'feature bits')
    for rt in (a,b):
        rt.init(8,*seeds(seed),historical=True)
    pending={}
    witness=None
    header=json.dumps({'seed':seed,'arm':arm,'perturbation':perturb,'iq_sha256':archive['iq_sha256']},
                      sort_keys=True,separators=(',',':')).encode()+b'\n'
    session_hash=hashlib.sha256()
    if trace:
        trace.write(header)
    for i,(x,old) in enumerate(zip(features,archive['rows'])):
        receipts=[]
        if i in pending:
            ident,y=pending[i]
            assert a.reply(ident,y,i)==b.reply(ident,y,i)==1
            receipts.extend((ident,y))
        row,leaves=a.step(x)
        other,other_leaves=b.step(x)
        d=row.decision
        data=canonical(row,leaves,a.state())
        assert data==canonical(other,other_leaves,b.state()), (seed,arm,i,'decision bits')
        if d.ticket.id:
            pending[i+3]=(d.ticket.id,int(rec.y[i]))
        if not perturb:
            counters['windows']+=1
            counters['active_replies']+=bool(receipts)
            for key in ('raw','public','available','generation'):
                counters[f'changed_{key}_from_archive']+=getattr(d,key)!=old[key]
            counters['changed_ticket_id_from_archive']+=d.ticket.id!=old['ticket']
            counters['score_words_changed_from_archive']+=sum(
                struct.pack('<f',getattr(d,k))!=struct.pack('<f',old[k]) for k in Decision.scores)
        packet_digest=hashlib.sha256(wire[i].tobytes()+mask[i].astype('<u8').tobytes()).digest()
        payload=packet_digest+x.astype('<f4').tobytes()+data+struct.pack('<2i',*(receipts or [0,0]))
        session_hash.update(payload)
        if trace:
            trace.write(payload)
        if i==57 and seed==25008 and arm=='cross_room':
            score=d.fall_score
            witness=dict(wire_sha256=digest(wire[i].tobytes()),mask_sha256=digest(mask[i].astype('<u8').tobytes()),
                         long_score=d.long_score,long_score_bits=struct.pack('>f',d.long_score).hex(),
                         fall_score=score,fall_score_bits=struct.pack('>f',score).hex(),
                         gate_at_068=score >= .68,public=d.public,forced=d.raw,
                         split_leaves=leaves[[40,46,96,102]].tolist(),
                         state_sha256=digest(a.state().tobytes()))
    n=0
    closing=[]
    while True:
        ta,tb=a.audit(),b.audit()
        assert (ta is None)==(tb is None)
        if ta is None:
            break
        assert bytes(ta)==bytes(tb)
        label=int(rec.y[ta.window])
        closing.append((ta,label))
    for ta,label in closing[::-1]:
        assert a.reply(ta.id,label,67)==b.reply(ta.id,label,67)==1
        n+=1
    assert a.state().tobytes()==b.state().tobytes()
    audit_bytes=bytes([n])+b''.join(bytes(t)+struct.pack('<i',y) for t,y in closing)+a.state().tobytes()
    session_hash.update(audit_bytes)
    if trace:
        trace.write(audit_bytes)
    counters['audit_replies']+=n
    return session_hash.hexdigest(),witness


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,default=OUTPUT/'parity.json')
    p.add_argument('--trace',type=Path)
    p.add_argument('--quick',action='store_true')
    p.add_argument('--compiler',default='cc')
    p.add_argument('--second-compiler',default='cc')
    args=p.parse_args()
    ledger=ROOT/'results/showdown/sealed.jsonl.gz'
    rows=load_rows(ledger)
    original=next(r for r in rows if (r['seed'],r['arm'])==(25008,'cross_room'))
    header=ROOT/'native/final_model.h'
    with tempfile.TemporaryDirectory(prefix='shiftproof-parity-') as scratch:
        tmp=Path(scratch)
        # A dummy calibration keeps the same bridge entry points available.
        shim=tmp/'archive.h'
        shim.write_text(f'#include "{header}"\nstatic const sp_calibration sp_source_calibration={{0}};\n')
        a=Runtime(tmp/'optimized.so',shim,compiler=args.compiler)
        b=Runtime(tmp/'alternate.so',shim,compiler=args.second_compiler,optimization='-O0' if args.quick else '-Os')
        counters=Counter()
        hashes={}
        trace_file=args.trace.open('wb') if args.trace else None
        try:
            writer=gzip.GzipFile(filename='',mode='wb',fileobj=trace_file,mtime=0,compresslevel=4) if trace_file else None
            try:
                for row in [original] if args.quick else rows:
                    hh,witness=session(a,b,row,writer,counters)
                    hashes[f"{row['seed']}/{row['arm']}"]=hh
                    if witness:
                        nominal=witness
            finally:
                if writer:
                    writer.close()
        finally:
            if trace_file:
                trace_file.close()
        variants={'original':nominal}
        for perturb in ('signed_byte','first_word','selective','extremes'):
            _,variants[perturb]=session(a,b,original,None,Counter(),perturb=perturb)
        assert nominal['wire_sha256']=='110ce45d7557ce938d72ae61055907f40eb6ccb9237df4cb044aeda05494be8d'
    result=dict(scope='Python driver with a shared C11 kernel, two independently compiled host libraries',
                python=platform.python_version(),numpy=np.__version__,
                compilers=[subprocess.check_output([c,'--version'],text=True).splitlines()[0]
                           for c in (args.compiler,args.second_compiler)], host=platform.machine(),
                optimization=['-O2','-O0' if args.quick else '-Os'], target_runtime_executed=False,
                source_ledger_sha256=digest(ledger.read_bytes()),sessions=len(hashes),**counters,
                bit_exact_score_mismatches=0,bit_exact_decision_or_state_mismatches=0,
                session_trace_sha256=hashes,witness=variants)
    if args.trace:
        result['trace_gzip_sha256']=digest(args.trace.read_bytes())
    args.output.write_text(json.dumps(result,indent=2)+'\n')
    print(f"{result['sessions']} sessions, {result['windows']} exact windows")
    print(json.dumps(variants,indent=2))


if __name__=='__main__':
    main()
