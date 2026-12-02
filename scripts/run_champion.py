#!/usr/bin/env python3
"""Fit and locally seal the frozen-first policy, then open fresh signed-I/Q rooms."""
import argparse
from collections import defaultdict
import gzip
import hashlib
import json
import math
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

import numpy as np
import scipy
from scipy.optimize import linprog

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from experiments import boosted_heads
from experiments.champion_stream import CONTINUOUS, EVENT_TTL, PHASES, PRIMARY, continuous, event_match, opportunities
from experiments.final_controller import Model, _audit_bound, _ridge, _upper_cut, fit_model, run_session
from experiments.showdown_controls import Controls
from experiments.showdown_rooms import CAL, CAPS, FIT, recording
from experiments.showdown_source import source_rooms
from scripts.champion_runtime import Runtime, wire_bytes
from scripts.finalist_features import FINALIST_NAMES, sequence_features
from scripts.run_showdown import pack, unpack

DEFAULT=ROOT/'results/champion'
DEV=tuple(range(30600,30608))
CONFIRM=tuple(range(31600,31624))
SOURCE_TEST=tuple(range(30400,30408))
ARMS=PRIMARY+CONTINUOUS


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dump(data):
    return json.dumps(data,sort_keys=True,separators=(',',':'),allow_nan=False)


def read(path):
    return json.loads(path.read_text())


def write(path,data):
    path.write_text(dump(data)+'\n')


def sources():
    files=[*Path('native/champion').glob('*.[ch]'), *Path('board_champion').rglob('*.c'),
           *Path('board_champion').rglob('CMakeLists.txt'),*Path('board_champion').rglob('Kconfig.projbuild'),
           Path('board_champion/sdkconfig.defaults'),Path('native/final_receiver.c'),
           Path('native/final_receiver.h'),Path('native/finalist_features.h'),Path('native/final_controller.h'),
           Path('scripts/champion_runtime.py'),Path('scripts/run_champion.py'),Path('scripts/finalist_features.py'),
           Path('scripts/run_showdown.py'),Path('tests/champion_bridge.c'),
           *Path('experiments').glob('*.py'),
           *(p for p in Path('experiments/incumbents').rglob('*') if p.suffix in ('.py','.c','.h'))]
    return {str(path):sha(ROOT/path) for path in sorted(files)}


def extract(rt,h):
    return rt.features(*wire_bytes(h))


def staging(rt, seeds, arm):
    xs,ys=[],[]
    for seed in seeds:
        rec=recording(seed,arm)
        xs.append(extract(rt,rec.h))
        ys.append(rec.y)
    return np.concatenate(xs),np.concatenate(ys)


def chart_parts(rt, x):
    a=rt.chart(x)
    logits=a[:,48:54]
    best=logits[:,:4].argmax(1)
    routine=logits[:,:3].argmax(1)
    order=np.sort(logits[:,:4],axis=1)
    gap=order[:,-1]-order[:,-2]
    fall=np.float32(.65)*logits[:,4]+np.float32(.35)*logits[:,5]
    return a,best,routine,np.c_[gap,a[:,54],fall].astype(np.float32)


def literal(value):
    if np.ndim(value):
        return '{'+','.join(literal(v) for v in value)+'}'
    return float(np.float32(value)).hex()+'f'


def train(out, tmp):
    orig=ROOT/'native/final_model.h'
    rt=Runtime(tmp/'bootstrap.so',orig,chart_only=True)
    clean,y=staging(rt,FIT,'fit')
    noisy,yn=staging(rt,FIT,'noise')
    cal,ycal=staging(rt,CAL[6:],'cal')
    corr,ycorr=staging(rt,CAL[:6],'cal')
    # Add post-quantizer noise views only to the noise expert's source pool.
    augmented=[]
    for seed in FIT:
        rec=recording(seed,'fit')
        rng=np.random.default_rng([seed,7112])
        iq=rec.h
        present=(iq!=0)
        rms=np.sqrt(np.mean(abs(iq)**2,axis=-1,keepdims=True))
        added=(rng.normal(size=iq.shape)+1j*rng.normal(size=iq.shape))*rms/np.sqrt(20.)
        corrupt=iq+added
        signed=lambda f:np.clip(np.rint(f),-128,127)
        augmented.append(extract(rt,np.where(present,signed(corrupt.real)+1j*signed(corrupt.imag),0)))
    noisy,yn=np.concatenate([noisy,np.concatenate(augmented)]),np.r_[yn,y]
    model=fit_model(clean,y,noisy,yn,cal,ycal,FINALIST_NAMES)
    model_path=out/'model_core.h'
    model.header(model_path)
    rt=Runtime(tmp/'normalization.so',model_path,chart_only=True)
    z=rt.chart(clean)[:,:48]
    short=np.zeros(48,bool); short[20:32]=short[34:44]=True
    long=np.zeros(48,bool); long[:20]=long[32:34]=True
    model.tree_dims,model.tree_cuts,model.tree_leaves=boosted_heads.fit(
        z,y,[np.ones(48,bool),short,long])
    model.header(model_path)
    write(out/'model.json',model.to_dict())
    rt=Runtime(tmp/'refit.so',model_path,chart_only=True)
    a,_,_,_=chart_parts(rt,clean)
    support=(a[:,55]==1)&(a[:,56]==0)
    shape=a[support,34:38].astype(float)
    anchor=shape.mean(0)
    scale=1/np.maximum(shape.std(0),.25)
    shape=(shape-anchor)*scale
    eig,basis=np.linalg.eigh(shape.T@shape/len(shape))
    gap=float(eig[-2]-eig[-3])
    basis=basis[:,-2:].T if gap>.08 and len(shape)>=64 else np.zeros((2,4))
    residual=shape-(shape@basis.T)@basis
    shape_cut=float(np.quantile(np.mean(residual**2,axis=1),.95)) if gap>.08 and len(shape)>=64 else 1e6

    a,best,_,design=chart_parts(rt,corr)
    correctness=[]
    for k in range(3):
        good=(best==k)&(a[:,55]==1)
        correctness.append(_ridge(design[good],(ycorr[good]==k).astype(float),.02).astype(np.float32))
    correctness=np.asarray(correctness,dtype=np.float32)
    a,best,routine,design=chart_parts(rt,cal)
    weak=np.float32(1.e-7)
    eligible=(a[:,55]==1)&~((cal[:,22]<weak)&(cal[:,42]<weak))
    negatives=np.where(eligible,design[:,2],-1.e5)[ycal!=3]
    fall=max(np.float32(.5),_upper_cut(negatives,.015))
    margins=correctness[routine,0]+correctness[routine,1]*design[:,0]+correctness[routine,2]*design[:,1]+correctness[routine,3]*design[:,2]
    cuts=[]
    for k in range(3):
        use=eligible&(best==k)&(design[:,2]<fall)
        opts=[]
        for c in np.linspace(.45,.99,55):
            release=use&(margins>=c)
            nc=int(np.sum(release&(ycal==k)))
            nw=int(np.sum(release&(ycal!=k)))
            if nc>=.80*(nc+nw):
                opts.append((nc,-nw,c))
        cuts.append(max(opts,default=(0,0,1.e6))[-1])
    clutter=[]
    observed=np.concatenate([clean,noisy])
    ax=rt.chart(observed)
    for e in (0,1):
        normal=(ax[:,56]==e)&(np.r_[y,yn]!=3)
        clutter.append(max(1.e-4,4*float(np.quantile(observed[normal,43],.90)))
                       if normal.any() else 1.e-4)
    calibration=dict(fall=fall,routine=cuts,shape_anchor=anchor,shape_scale=scale,
                     shape_basis=basis,shape_cut=shape_cut,weak_floor=weak,clutter_cut=clutter,
                     watch=[.20,.20,.20,.15],correctness=correctness)
    with (out/'champion_model.h').open('w') as fp:
        fp.write('#ifndef SP_CHAMPION_MODEL_H\n#define SP_CHAMPION_MODEL_H\n'
                 '#include "policy.h"\n#include "model_core.h"\n'
                 'static const sp_calibration sp_source_calibration = {\n')
        for name,value in calibration.items():
            fp.write(f'    .{name}={literal(value)},\n')
        fp.write('};\n#endif\n')
    write(out/'source_fit.json',dict(fit=list(FIT),correctness=list(CAL[:6]),threshold=list(CAL[6:]),
                                   noise_copies=len(y),shape_support=len(shape),shape_eigengap=gap,
                                   shape_active=bool(np.any(basis)),fall_cut=float(fall),routine_cuts=cuts))


def make_controls():
    h,x,y=source_rooms(FIT,'fit')
    hc,xc,yc=source_rooms(CAL,'cal')
    noisy=source_rooms(FIT,'noise')
    m=Model.from_dict(read(ROOT/'results/showdown/model.json'))
    return Controls(h,x,y,hc,xc,yc,m,noisy),m


def broker(rt,x,y,cap,seed, *, mode='normal', history=None, shift_from=32):
    rng,audit=(int(np.random.default_rng([seed,k]).integers(1,2**32)) for k in (7717,7303))
    rt.init(cap,rng,audit)
    forced,public,states,requests,receipts=[],[],[],[],[]
    waiting=defaultdict(list)
    def answer(t,now):
        if mode=='missing' and t.window>=shift_from:
            return
        label=int(y[t.window])
        adjudicated=mode not in ('incorrect','false_adjudication') or t.window<shift_from
        if mode in ('incorrect','false_adjudication') and t.window>=shift_from:
            label=(label+1)%4
            adjudicated=mode=='false_adjudication'
        rc=rt.reply(t.id,label,now,adjudicated=adjudicated)
        receipts.append([t.id,t.window,now,label,int(adjudicated),rc])
    for i,features in enumerate(x):
        for ticket in waiting.pop(i,[]):
            answer(ticket,i)
        row,_=rt.step(features)
        d=row.decision
        forced.append(d.raw); public.append(d.public)
        states.append([row.reasons,d.generation,row.proposed,row.cell,row.uniform])
        if d.ticket.id:
            t=d.ticket
            requests.append([t.id,t.window,t.kind,i,float(t.probability)])
            waiting[i+3].append(t)
    while (ticket:=rt.audit()) is not None:
        requests.append([ticket.id,ticket.window,ticket.kind,64,float(ticket.probability)])
        waiting[67].append(ticket)
    for now,tickets in sorted(waiting.items()):
        for ticket in tickets:
            answer(ticket,now)
    if history is not None:
        population=sum(v>=0 for v in public)
        audits={t[0]:t[1] for t in requests if t[2]==2}
        answers={r[0]:r[3] for r in receipts if r[5]==5}
        missing=sum(ident not in answers for ident in audits)
        errors=sum(ident in answers and answers[ident]!=public[w] for ident,w in audits.items())
        k=len(audits)
        tv=math.perm(population,k)/(2**32-1) if k else 0.0
        history.update(req=requests,receipts=receipts,state=states,forced=pack(forced),public=pack(public),
                       audit=dict(population=population,drawn=k,missing=missing,errors=errors,
                           ideal_inclusion=k/population if population else None,tv_upper=tv,
                           upper_count=_audit_bound(population,k,errors+missing,.05-tv) if k else None))
    return np.asarray(forced),np.asarray(public),[t[1] for t in requests]


def metrics(truth, public, tickets):
    p=np.asarray(public)
    y=np.asarray(truth)
    return [int(n) for n in (len(p),np.sum(y==3),len(tickets),np.sum((p>=0)&(p==y)),
                np.sum((p>=0)&(p!=y)),np.sum((p==3)&(y==3)),np.sum((p==3)&(y!=3)),np.sum(p==-2))]


def staged(rt, controls, old, seed, arm):
    rec=recording(seed,arm)
    x=extract(rt,rec.h)
    history={}
    points={}
    for cap in CAPS:
        points[f'champion/{cap}']=broker(rt,x,rec.y,cap,seed,history=history if cap==8 else None)
    p=sequence_features(rec.h)
    points.update(controls.run(rec.h,p,rec.y))
    for name,cap,align,query in (('B+/0',0,True,'none'),('B+/8',8,True,'disagreement'),
                                ('frozen_calibrated',0,False,'none'),('B+/4',4,True,'disagreement')):
        rows,receipts,_=run_session(old,p,rec.y,cap=cap,seed=seed,audit_seed=seed+1,align=align,query=query)
        points[name]=([r['raw'] for r in rows],[r['public'] for r in rows],[r['issue_window'] for r in receipts])
    # Alternate labels are revealed only to the broker, on the same query clock.
    swap=rec.y.copy()
    suffix=swap[32:]
    suffix[:]=np.where(suffix==0,1,np.where(suffix==1,0,suffix))
    _,public_zero,_=broker(rt,x,swap,0,seed)
    assert np.array_equal(public_zero,points['champion/0'][1])
    altered={}
    for mode in ('normal','missing','incorrect','false_adjudication'):
        log={}
        _,public,tickets=broker(rt,x,swap,8,seed,mode=mode,history=log)
        assert log['public'][:35]==history['public'][:35] and log['state'][:35]==history['state'][:35]
        assert [r for r in log['req'] if r[3]<35]==[r for r in history['req'] if r[3]<35]
        altered[mode]=dict(suffix=metrics(swap[32:],public[32:],tickets),
                           changes=int(np.sum(public!=unpack(history['public']))),**log)
    results={name:metrics(rec.y,pt[1],pt[2]) for name,pt in points.items()}
    return dict(seed=seed,arm=arm,iq_sha256=hashlib.sha256(rec.h.tobytes()).hexdigest(),
                truth=pack(rec.y),points=results,primary=history,hidden=altered,
                original_suffix=metrics(rec.y[32:],unpack(history['public'])[32:],[]),
                public={n:pack(points[n][1]) for n in
                        ('champion/0','champion/8','B+/0','B+/8','final_frozen/cut4','frozen_calibrated')})


def event_room(rt,seed,arm):
    stream=continuous(seed,arm)
    reference=continuous(seed,arm,reference=True)
    phases=sorted(set(PHASES+(stream.phase,)))
    alerts={}
    aux={}
    window={}
    for phase in phases:
        h,clock,truth=opportunities(stream,phase)
        x=extract(rt,h)
        _,public,tickets=broker(rt,x,truth,0,seed)
        alerts[phase]=clock[public==3].tolist()
        window[phase]=metrics(truth,public,tickets)
        if phase==stream.phase:
            href,_,_=opportunities(reference,phase)
            _,refpub,_=broker(rt,extract(rt,href),truth,0,seed)
            aux['reference_or']=sorted(set(alerts[phase])|set(clock[refpub==3].tolist()))
    rolling=sorted(set(t for phase in PHASES for t in alerts[phase]))
    policies={'random_phase':alerts[stream.phase],'phase_zero':alerts[0],
              'phase_4s':alerts[16],'rolling_2s':rolling,**aux}
    return dict(seed=seed,arm=arm,iq_sha256=hashlib.sha256(stream.iq.tobytes()).hexdigest(),phase=stream.phase,
                fall_onsets=stream.falls.tolist(),window=window,
                events={k:event_match(v,stream.falls,stream.occupied,EVENT_TTL) for k,v in policies.items()})


def generate(out,rt,seeds,arms):
    controls,old=make_controls()
    part=out.with_suffix('.partial')
    with part.open('wb') as file, gzip.GzipFile(filename='',fileobj=file,mode='wb',mtime=0) as gz:
        for seed in seeds:
            for arm in arms:
                row=staged(rt,controls,old,seed,arm) if arm in PRIMARY else event_room(rt,seed,arm)
                gz.write((dump(row)+'\n').encode())
            print('simulated room',seed,flush=True)
    part.replace(out)


def ledger(path):
    with gzip.open(path,'rt') as fp:
        return [json.loads(l) for l in fp]


def lp(points, target, endpoint):
    # Columns n, falls, queries, correct, wrong, hits, false falls, unavailable.
    value=3 if endpoint=='service' else 5
    constraints=[2,4,6]
    a=np.array(list(points.values()),dtype=float)
    c=-a[:,value]
    res=linprog(c,A_ub=a[:,constraints].T,b_ub=np.asarray(target)[constraints],
                A_eq=np.ones((1,len(a))),b_eq=[1.],bounds=(0,1),method='highs')
    if not res.success:
        raise ValueError(res.message)
    weights={name:float(w) for name,w in zip(points,res.x) if w>1.e-8}
    return float(-res.fun),weights


def aggregate(rows):
    return {policy:np.sum([r['points'][policy] for r in rows],axis=0)
            for policy in rows[0]['points']}


def fixed_budget_mixtures(rows):
    mixes={}
    for arm in PRIMARY:
        total=aggregate([r for r in rows if r['arm']==arm])
        comparators={k:v for k,v in total.items() if not k.startswith('champion/')}
        n,f=total['champion/8'][:2]
        limits=[n,f,8*len(DEV),0,.08*n,0,.02*(n-f),0]
        mixes[arm]={end:lp(comparators,limits,end)[1] for end in ('service','fall')}
    return mixes


def summarize(rows, mixtures):
    summary={}
    for arm in PRIMARY:
        grouped=[r for r in rows if r['arm']==arm]
        total=aggregate(grouped)
        comparators={k:v for k,v in total.items() if not k.startswith('champion/')}
        selected=('champion/0','champion/8','B+/0','B+/8','final_frozen/cut4','frozen_calibrated')
        arm_summary=dict(count_names=['windows','falls','queries','correct','wrong','hits','false_falls','unavailable'],
                         counts={n:total[n].tolist() for n in selected},frontier={},fixed_mixture={},hidden={})
        for cap in CAPS:
            counts=total[f'champion/{cap}']
            arm_summary['frontier'][str(cap)]={e:dict(zip(('value','weights'),lp(comparators,counts,e)))
                                               for e in ('service','fall')}
        n,f=total['champion/8'][:2]
        limits=np.asarray([8*len(grouped),.08*n,.02*(n-f)])
        for e in ('service','fall'):
            mixed=sum(w*comparators[k] for k,w in mixtures[arm][e].items())
            arm_summary['fixed_mixture'][e]=dict(counts=mixed.tolist(),feasible=bool(np.all(mixed[[2,4,6]]<=limits+1.e-8)))
        arm_summary['hidden']['original_suffix']=np.sum([r['original_suffix'] for r in grouped],axis=0).tolist()
        arm_summary['hidden']['unchanged_IQ_cap0_changed_decisions']=0
        for mode in ('normal','missing','incorrect','false_adjudication'):
            a=[r['hidden'][mode] for r in grouped]
            arm_summary['hidden'][mode]=dict(suffix=np.sum([r['suffix'] for r in a],axis=0).tolist(),
                                             changed=sum(r['changes'] for r in a),
                                             receipts=sum(len(r['receipts']) for r in a))
        summary[arm]=arm_summary
        paired={}
        nrooms=len(grouped)
        rng=np.random.default_rng([7017,PRIMARY.index(arm)])
        indices=rng.integers(0,nrooms,(4096,nrooms))
        for name in ('champion/0','B+/0','B+/8','final_frozen/cut4','frozen_calibrated'):
            difference=np.asarray([np.subtract(r['points']['champion/8'],r['points'][name])
                                   for r in grouped])
            resampled=difference[indices].sum(axis=1)
            paired[name]=dict(correct_count_difference=int(difference[:,3].sum()),
                              fall_hit_difference=int(difference[:,5].sum()),
                              paired_percentile_95=np.percentile(resampled[:,[3,5]],[2.5,97.5],axis=0).tolist())
        arm_summary['paired_counts']=paired
        audits=[r['primary']['audit'] for r in grouped]
        arm_summary['retrospective_audit']=dict(drawn=sum(a['drawn'] for a in audits),
            missing=sum(a['missing'] for a in audits),errors=sum(a['errors'] for a in audits),
            rooms_without_draw=sum(a['drawn']==0 for a in audits),
            worst_upper_fraction=max((a['upper_count']/a['population'] for a in audits if a['drawn']),default=None))
    for arm in CONTINUOUS:
        group=[r for r in rows if r['arm']==arm]
        if not group:
            continue
        summary[arm]={}
        for policy in group[0]['events']:
            rr=[r['events'][policy] for r in group]
            keys=('events','hits','misses','unmatched_occupied','unmatched_empty','occupied_slots','empty_slots')
            counts={k:sum(r[k] for r in rr) for k in keys}
            delays=[d for r in rr for d in r['delays_s']]
            counts['delay_p50_p95_s']=np.percentile(delays,[50,95]).tolist() if delays else None
            summary[arm][policy]=counts
    return summary


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('stage',choices=('develop','confirm','replay'))
    ap.add_argument('--output',type=Path,default=DEFAULT)
    args=ap.parse_args()
    out=args.output.resolve()
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='champion-study-') as scratch:
        tmp=Path(scratch)
        if args.stage=='develop':
            if (out/'seal.json').exists() or (out/'confirmation.jsonl.gz').exists():
                ap.error('use a fresh output directory for development')
            before=sources()
            train(out,tmp)
            rt=Runtime(tmp/'run.so',out/'champion_model.h')
            generate(out/'development.jsonl.gz',rt,DEV,PRIMARY)
            generate(out/'source_test.jsonl.gz',rt,SOURCE_TEST,PRIMARY)
            mixes=fixed_budget_mixtures(ledger(out/'development.jsonl.gz'))
            write(out/'mixtures.json',mixes)
            assert sources()==before, 'source changed during development'
            artifacts=('model.json','model_core.h','champion_model.h','source_fit.json','development.jsonl.gz',
                       'source_test.jsonl.gz','mixtures.json')
            write(out/'seal.json',dict(version=1,custody='local preconfirmation content hashes',
                fit=list(FIT),correctness=list(CAL[:6]),threshold=list(CAL[6:]),source_test=SOURCE_TEST,
                dev=DEV,confirmation=CONFIRM,arms=ARMS,caps=CAPS,phase_slots=PHASES,
                primary_cap=8,paired_bootstrap_draws=4096,deadline_slots=EVENT_TTL,refractory_slots=EVENT_TTL,
                constraints=dict(query=8,wrong=.08,far=.02),source=before,
                frozen={n:sha(out/n) for n in artifacts},inherited_model_sha256=sha(ROOT/'results/showdown/model.json'),
                environment=dict(python=platform.python_version(),numpy=np.__version__,scipy=scipy.__version__,
                    compiler=subprocess.check_output(['cc','--version'],text=True).splitlines()[0])))
            print('Frozen before fresh confirmation',sha(out/'seal.json'),flush=True)
        else:
            seal=read(out/'seal.json')
            assert seal['source']==sources() and seal['confirmation']==list(CONFIRM)
            assert all(sha(out/k)==v for k,v in seal['frozen'].items())
            assert seal['inherited_model_sha256']==sha(ROOT/'results/showdown/model.json')
            rt=Runtime(tmp/'run.so',out/'champion_model.h')
            target=out/'confirmation.jsonl.gz'
            if args.stage=='confirm' and target.exists():
                ap.error('confirmation already exists; use replay')
            output=target if args.stage=='confirm' else tmp/'replayed.jsonl.gz'
            generate(output,rt,CONFIRM,ARMS)
            summary=summarize(ledger(output),read(out/'mixtures.json'))
            if args.stage=='confirm':
                write(out/'confirmation.json',dict(seal=sha(out/'seal.json'),ledger=sha(output),summary=summary))
            else:
                assert sha(output)==sha(target)
                assert summary==read(out/'confirmation.json')['summary']
                print('Fresh confirmation reproduced byte for byte')


if __name__=='__main__':
    main()
