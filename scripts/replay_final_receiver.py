"""Replay signed bytes, masks and delayed replies through the C worker and Python reference."""
import argparse
import ctypes as ct
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from experiments.final_controller import Controller, Model
from experiments.showdown_rooms import recording
from scripts.finalist_features import sequence_features

class Ticket(ct.Structure):
    _fields_=[('epoch',ct.c_uint32),('id',ct.c_uint),('window',ct.c_uint),
              ('kind',ct.c_uint),('probability',ct.c_float)]

class Decision(ct.Structure):
    ints=('raw','public','activity_raw','available','expert','aligned','updated','disagreement')
    scores=('confidence','activity_score','fall_score','short_score','long_score','quality','shift','query_probability')
    _fields_=([(s,ct.c_int) for s in ints]+[(s,ct.c_float) for s in scores]+
              [('generation',ct.c_uint),('queries',ct.c_uint),('ticket',Ticket)])


def compile_core(tmp):
    flags=['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-fPIC','-I',str(ROOT/'native')]
    objs=[]
    for name in ('final_receiver','finalist_features','final_controller'):
        obj=tmp/f'{name}.o'
        renames=['-D'+fn+'=probe_'+fn for fn in ('malloc','free','calloc','realloc','aligned_alloc')]
        subprocess.run([*flags,*renames,'-c',ROOT/f'native/{name}.c','-o',obj],check=True)
        objs.append(obj)
    so=tmp/'replay.so'
    subprocess.run([*flags,'-shared',*objs,ROOT/'tests/final_receiver_replay.c','-lm','-o',so],check=True)
    lib=ct.CDLL(str(so))
    lib.replay_step.argtypes=[ct.c_void_p,ct.c_void_p,ct.c_void_p,ct.POINTER(Decision),ct.c_void_p]
    return lib


def replay(lib,model,seed,arm,sealed=None):
    rec=recording(seed,arm)
    x=sequence_features(rec.h)
    wire=np.zeros((64,32,64,2),np.int8)
    bins=np.r_[np.arange(38,64),np.arange(1,27)]
    wire[:,:,bins,0]=rec.h.imag
    wire[:,:,bins,1]=rec.h.real
    present=np.any(rec.h!=0,axis=-1).astype(np.uint8)
    ptr=lambda a:ct.c_void_p(a.ctypes.data)
    active,audit=13371,50681
    if sealed is not None:
        # Match the independent draws frozen in run_showdown.predictions.
        active,audit=(int(np.random.default_rng([seed,key]).integers(1,2**32))
                      for key in (919,2651))
        assert hashlib.sha256(wire[:,:,bins,:].tobytes()).hexdigest()==sealed['iq_sha256']
    ref=Controller(model,8,active,epoch=17,audit_seed=audit)
    assert lib.replay_init(active,audit)==1 and lib.replay_edges()==1
    pending={}; features=[]; max_error=0.; receipts=0; timings=[]; audits=[]
    def reply(ticket,window):
        nonlocal receipts
        y=int(rec.y[window])
        assert ref.reply(17,ticket,y) and lib.replay_reply(17,ticket,y)==1
        assert not ref.reply(17,ticket,y) and lib.replay_reply(17,ticket,y)==0
        receipts+=1
    for i in range(64):
        if i in pending: reply(*pending[i])
        c=Decision(); feat=np.zeros(48,np.float32); times=np.zeros(33,np.uint64)
        assert lib.replay_step(ptr(wire[i]),ptr(present[i]),ptr(feat),ct.byref(c),ptr(times))==1
        py=ref.step(x[i])
        for k in (*Decision.ints,'generation','queries'):
            assert getattr(c,k)==py[k],(i,k,getattr(c,k),py[k])
        assert c.ticket.id==py['ticket']
        if sealed is not None:
            row=sealed['rows'][i]
            for k in (*Decision.ints,'generation','queries'):
                assert getattr(c,k)==row[k],(seed,arm,i,k)
            assert c.ticket.id==row['ticket'],(seed,arm,i,'ticket')
            assert max(abs(getattr(c,k)-row[k]) for k in Decision.scores)<.004
        if c.ticket.id:
            assert (c.ticket.epoch,c.ticket.window,c.ticket.kind)==(17,i,1)
            assert abs(c.ticket.probability-py['query_probability'])<1e-7
            assert lib.replay_reply(17,c.ticket.id,int(rec.y[i]))==0
            assert lib.replay_reply(18,c.ticket.id,int(rec.y[i]))==0
            pending[i+3]=(c.ticket.id,i)
        max_error=max(max_error,max(abs(getattr(c,k)-py[k]) for k in Decision.scores))
        features.append(feat); timings.append(times)
    while True:
        t=Ticket()
        a=ref.draw_audit()
        assert bool(lib.replay_audit(ct.byref(t)))==(a is not None)
        if a is None: break
        assert (t.id,t.window,t.epoch,t.kind)==(a['id'],a['window'],a['epoch'],a['kind'])
        assert abs(t.probability-a['probability'])<1e-7
        audits.append((t.id,t.window))
    for ticket,window in reversed(audits): reply(ticket,window)
    if sealed is not None:
        fields=('id','window','kind','generation','predicted','short_fall','long_fall','answered','label')
        assert len(ref.requests)==len(sealed['receipts'])
        for current,expected in zip(ref.requests,sealed['receipts']):
            assert all(current[k]==expected[k] for k in fields),(seed,arm,current,expected)
            assert abs(current['probability']-expected['probability'])<1e-7
    actual=np.asarray(features)
    np.testing.assert_allclose(actual,x,rtol=2.e-3,atol=3.e-4)
    assert max_error<.004,max_error
    us=np.array(timings,dtype=float)/1000
    def stats(a): return dict(zip(('p50','p95','p99','max'),np.percentile(a,[50,95,99,100]).tolist()))
    return dict(seed=seed,arm=arm,slots=int(present.size),packets=int(present.sum()),erasures=int((1-present).sum()),
                equal_public_forced_and_controller_transitions=64,matching_paid_replies=receipts,
                max_absolute_feature_error=float(np.max(abs(actual-x))),max_absolute_controller_error=max_error,
                direct_production_allocator_calls=lib.direct_allocations(),source='signed simulated receiver bytes',
                host_microseconds={'slot':stats(us[:,:32]),'32_slots_and_decision':stats(us[:,32])})


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--seed',type=int,default=24000)
    p.add_argument('--model',type=Path,default=ROOT/'results/showdown/model.json',help='frozen source model JSON')
    p.add_argument('--sealed-ledger',type=Path,help='also match the archived room, packet bytes and paid-ticket schedule')
    p.add_argument('--out',type=Path,default=ROOT/'results/deployment/worker_replay.json')
    a=p.parse_args()
    arms=('cross_room','care_events','combined')
    selected={}
    if a.sealed_ledger:
        from scripts.run_showdown import load_rows
        selected={r['arm']:r for r in load_rows(a.sealed_ledger) if r['seed']==a.seed}
        if any(arm not in selected for arm in arms):
            p.error('the requested room and all three replay arms must occur in the ledger')
    with tempfile.TemporaryDirectory(prefix='b-worker-replay-') as path:
        tmp=Path(path)
        lib=compile_core(tmp)
        model=Model.from_dict(json.loads(a.model.read_text()))
        header=tmp/'model.h'; model.header(header)
        assert header.read_bytes()==(ROOT/'native/final_model.h').read_bytes()
        sessions=[replay(lib,model,a.seed,arm,selected.get(arm)) for arm in arms]
    result=dict(board_execution=False,host=platform.platform(),clock_hz=4,
                queue_tests=['radio wrap','duplicate and stale','same-slot replacement','one future slot buffered',
                'eviction','MAC/channel/profile filtering','10,000 erased slots and clock rebase'],sessions=sessions)
    if a.sealed_ledger:
        result['sealed_ledger_sha256']=hashlib.sha256(a.sealed_ledger.read_bytes()).hexdigest()
    assert all(x['direct_production_allocator_calls']==0 for x in sessions)
    a.out.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps(result,indent=2))


if __name__=='__main__': main()
