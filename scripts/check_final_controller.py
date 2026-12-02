#!/usr/bin/env python3
"""Replay source-fitted controller and adversarial timing fixtures through the C11 ABI."""
import argparse
import ctypes as ct
import json
import math
from dataclasses import replace
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import numpy as np
from experiments.final_controller import Controller, Model, F, DIM, U32, _audit_bound, run_session
from experiments.showdown_rooms import DEV, recording
from experiments.showdown_source import train
from scripts.finalist_features import sequence_features

I, U, F32 = ct.c_int, ct.c_uint32, ct.c_float
P = ct.c_void_p


def fs(names,typ):
    return [(name,typ) for name in names.split()]


class Ticket(ct.Structure):
    _fields_ = fs("epoch id window kind", U) + fs("probability",F32)


class Decision(ct.Structure):
    _fields_ = (fs("raw public_label activity_raw available expert aligned updated disagreement", I)
                + fs("confidence activity_score fall_score short_score long_score quality shift query_probability", F32)
                + fs("generation queries",U) + [("ticket",Ticket)])


class Request(ct.Structure):
    _fields_ = (fs("window kind generation",U)+fs("predicted short_fall long_fall answered label",I)
                + fs("probability",F32))


class Session(ct.Structure):
    _fields_ = (fs("mean second",F32*DIM)+fs("epoch active_rng audit_rng windows cap reserve spent active audit generation updates streak",U)
                + fs("issued_generation wrong correct",U*4) + fs("short_votes long_votes last_vote",U)
                + fs("prev_quality align fall_head query_mode",I)
                + fs("accepted audit_remaining",ct.c_uint64)+[("public_labels",ct.c_int8*64),("requests",Request*24)])


def compile_model(directory,model,name):
    path = Path(directory)
    model.header(path/(name+".h"))
    src = path/(name+".c")
    src.write_text('#include "'+name+'.h"\nconst bf_model *fixture(void){return &bf_source_model;}\n'
                   'unsigned session_size(void){return sizeof(bf_session);}\n')
    so = path/(name+".so")
    subprocess.run(["cc","-std=c11","-O2","-ffp-contract=off","-Wall","-Werror","-shared","-fPIC",
                    "-I",str(ROOT/"native"),str(ROOT/"native/final_controller.c"),str(src),"-o",str(so),"-lm"],check=True)
    lib = ct.CDLL(str(so))
    assert lib.session_size() == ct.sizeof(Session)
    lib.fixture.restype = P
    lib.bf_init.argtypes = [P,P,U,U,U,U]
    lib.bf_step.argtypes = [P,P,P,P]
    lib.bf_reply.argtypes = [P,U,U,I]
    lib.bf_audit.argtypes = [P,P]
    return lib


def same_state(py,s):
    np.testing.assert_allclose(s.mean,py.mean,atol=2.e-5,rtol=2.e-5)
    np.testing.assert_allclose(s.second,py.second,atol=3.e-5,rtol=2.e-5)
    assert list(s.wrong)==py.wrong and list(s.correct)==py.correct
    assert list(s.issued_generation)==py.last
    assert list(s.public_labels[:s.windows])==py.public_labels
    for name in ("active_rng","audit_rng","windows","cap","reserve","active","audit","generation",
                 "updates","streak","short_votes","long_votes","last_vote","prev_quality","align",
                 "fall_head","query_mode"):
        assert getattr(s,name)==getattr(py,name), (name,getattr(s,name),getattr(py,name))
    assert s.spent == len(py.requests)
    for i,r in enumerate(py.requests):
        req = s.requests[i]
        for name in ("window","kind","generation","predicted","short_fall","long_fall","answered"):
            assert getattr(req,name)==r[name]
        if r["answered"]:
            assert req.label==r["label"]
        assert abs(req.probability-r["probability"])<1e-7


def replay(lib,model,stream,truth,cap,query,align=True,fall=True,delayed=False,prefix=24):
    epoch, seed, audit_seed = 13, 873171929, 371948129
    py = Controller(model,cap,seed,align,fall,query,epoch,audit_seed)
    s, d, ticket = Session(), Decision(), Ticket()
    cp = ct.byref(s)
    m = lib.fixture()
    assert lib.bf_init(cp,m,cap,seed,audit_seed,epoch)
    s.align, s.fall_head, s.query_mode = align, fall, py.query_mode
    if not s.query_mode:
        # The query-disabled ABI is a frozen option; it consumes neither budget.
        s.reserve=0
    def answer(epoch_id,request,label,expected):
        assert py.reply(epoch_id,request,label)==expected
        assert lib.bf_reply(cp,epoch_id,request,label)==expected
    pending, opened, decisions = {},set(), []
    opened_prefix, saved = set(), None
    err, evolved, expired, voted, unavailable = 0.,False,False,False,False
    past = []
    for i,feature in enumerate(stream):
        for rid in reversed(pending.get(i,[])):
            r = py.requests[rid-1]
            label = int(truth[r["window"]])
            expired |= r["generation"] != py.generation
            answer(epoch,rid,label,True)
            answer(epoch,rid,label,False)
            opened.add(r["window"])
        before = bytes(s)
        if i==7:
            invalid = np.full(DIM,np.nan,dtype=F)
            assert not lib.bf_step(cp,m,invalid.ctypes.data,ct.byref(d))
            assert bytes(s)==before
        x = np.ascontiguousarray(feature,dtype=F)
        row = py.step(x)
        assert lib.bf_step(cp,m,x.ctypes.data,ct.byref(d))
        for key,typ in Decision._fields_[:-1]:
            value=getattr(d,key)
            ref=row["public" if key=="public_label" else key]
            if typ == F32:
                error=abs(value-ref)
                err=max(err,error)
                assert np.isclose(value,ref,rtol=2e-5,atol=5e-6), (i,key,value,ref)
            else:
                assert value == ref,(i,key,value,ref)
        assert d.ticket.id == row["ticket"]
        evolved |= bool(d.updated)
        unavailable |= not d.available
        voted |= s.short_votes>=2 or s.long_votes>=2
        if d.ticket.id:
            t=d.ticket
            assert (t.epoch,t.window,t.kind)==(epoch,i,1)
            assert np.isclose(t.probability,row["query_probability"])
            # No early call, duplicate, invalid epoch or malformed label mutates state.
            answer(epoch,t.id,3,False)
            answer(epoch+1,t.id,3,False)
            answer(epoch,t.id,9,False)
            if not delayed or t.id % 6 != 0:
                due=i+3+(5 if delayed and t.id%4==1 else 0)
                pending.setdefault(due,[]).append(t.id)
        same_state(py,s)
        past.append((row.copy(),bytes(s)))
        if i==prefix:
            opened_prefix=opened.copy()
            saved=tuple(past)
        decisions.append(d.public_label)
    accepted=decisions.copy()
    while True:
        r=py.draw_audit()
        issued=lib.bf_audit(cp,ct.byref(ticket))
        assert bool(r)==bool(issued)
        if not r:
            break
        assert (ticket.epoch,ticket.id,ticket.window,ticket.kind)==(epoch,r["id"],r["window"],2)
        assert abs(ticket.probability-r["probability"])<1.e-7
        answer(epoch,ticket.id,int(truth[r["window"]]),True)
        assert py.public_labels==accepted
        same_state(py,s)
    assert s.spent<=cap
    return (dict(windows=len(stream),queries=s.spent,active=s.active,audits=s.audit,
                 max_absolute_score_error=err,updated=evolved,expired_reply=expired,
                 repeated_witness=voted,unavailable=unavailable,generations=s.generation),
            saved,opened_prefix)


def engineered(template):
    m=replace(template,unit=np.ones(DIM,F),mean=np.zeros(DIM,F),scale=np.ones(DIM,F),
              anchor=np.zeros(DIM,F),variance=np.ones(DIM,F),weight=np.zeros_like(template.weight),
              bias=np.tile(np.array([.6,.2,.1,.1,.7,.25],F),(2,1)),quality_weight=np.array([0,0,0,0,0,1],F),
              quality_cut=.2,unavailable_cut=.5,shift_cut=.22,activity_cut=np.full(3,.17,F),fall_cut=.60,
              class_fall_cut=.1,noise=1,tree_dims=None,tree_cuts=None,tree_leaves=None,block_groups=(),block_cov=())
    m.weight[:,4,0,20]=.55
    x=np.zeros((64,DIM),F)
    x[:,45:47]=1
    x[21:43,20]=-1
    x[31:35,47]=.7
    x[45:52,47]=.3
    x[53:,0]=3
    y=np.resize(np.array([3,3,3,3,3,3,3,-1,1]),64)
    return m,x,y


def audit_coverage_check():
    """Exhaust all block sizes, ticket counts and possible error totals."""
    cases, worst = 0, 0.
    for n in range(1,65):
        for k in range(min(2,n)+1):
            ranks = math.perm(n,k)
            delta = (ranks+1)/U32 if k else 0.
            upper = [_audit_bound(n,k,e,.05-delta) for e in range(k+1)]
            for total in range(n+1):
                bad = sum(math.comb(total,e)*math.comb(n-total,k-e)*math.factorial(k)
                          for e in range(k+1) if e <= total and k-e <= n-total and upper[e] < total)
                # Each bad rank has at most ceil(D/K) nonzero seed preimages,
                # and hardware may remap one zero seed to a nonzero seed.
                upper_risk = (bad*((U32+ranks-1)//ranks)+int(bad>0))/U32
                worst = max(worst,upper_risk)
                cases += 1
    assert worst <= .05
    return dict(population_sizes=64, audit_cap=2, population_error_total_cases=cases,
                worst_noncoverage_upper_bound_under_uniform_seed=worst)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",type=Path,help="frozen source model JSON; otherwise refit source only")
    parser.add_argument("--output",type=Path,default=ROOT/"results/finalist/controller_checks.json")
    args=parser.parse_args()
    model=Model.from_dict(json.loads(args.model.read_text())) if args.model else train()[0]["all"]
    sample=recording(DEV[0],"cross_room")
    feature=sequence_features(sample.h)
    report={"finite_block_audit_enumeration":audit_coverage_check()}
    with TemporaryDirectory() as work:
        lib=compile_model(work,model,"source")
        for cap,query,align,fall in [(0,"none",False,True),(1,"disagreement",True,True),
                            (2,"uniform",True,True),(4,"timed",True,False),
                            (8,"disagreement",True,True),(24,"disagreement",True,True)]:
            key=f"source_{query}_{cap}"
            report[key]=replay(lib,model,feature,sample.y,cap,query,align,fall)[0]
        m,x,y=engineered(model)
        lib=compile_model(work,m,"fixture")
        report["extended_feedback"],first,opened=replay(lib,m,x,y,24,"timed",delayed=True)
        for k in ("updated","expired_reply","repeated_witness","unavailable"):
            assert report["extended_feedback"][k],k
        # Keep only the already delivered, charged answers fixed. Permute all
        # others, even those for earlier observed windows with unopened tickets.
        other=np.array([i for i in range(64) if i not in opened])
        y2=y.copy()
        y2[other]=np.random.default_rng(12471).permutation(y[other])
        assert np.any(y2!=y)
        _,second,_=replay(lib,m,x,y2,24,"timed",delayed=True)
        assert first==second
        report["unopened_label_permutation"]=dict(prefix_windows=len(first),labels_opened=len(opened),
                         labels_permuted=len(other),label_values_changed=int(np.sum(y!=y2)),
                         identical="all decisions, head outputs, issued tickets and complete C session bytes")
        assert run_session(m,x,y,cap=0,audit_seed=2)[1]==[]
        _,paid,audit=run_session(m,x,y,cap=8,audit_seed=2,respond=lambda w,k: False)
        assert paid and all(not r["answered"] for r in paid)
        assert audit[0]["error_upper_count_95"]==audit[0]["population"]
        report["all_replies_missing"]=dict(charged=len(paid),audit=audit[0])
    args.output.parent.mkdir(exist_ok=True,parents=True)
    args.output.write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    main()
