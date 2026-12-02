"""Room-paired inference and constrained causal-policy mixtures."""
import csv
import json
import numpy as np
from scipy.optimize import linprog
from experiments.showdown_rooms import CAPS, PRIMARY, SEALED
from experiments.showdown_controls import SUPERVISED

N,Q,W,S,FP,TP,F,NEG,PUB,F1,AV = range(11)
DRAWS = 2048


def write_table(path, rows):
    with path.open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def count(y, raw, pred, issued):
    ok,fall = pred >= 0,y == 3
    correct = ok & (y == pred)
    classes = np.unique(y[y>=0])
    f1s = [2*np.sum((raw==k)&(y==k))/(np.sum(y==k)+np.sum(raw==k)) for k in classes]
    return [len(y),len(issued),ok.sum()-correct.sum(),correct.sum(),sum((pred==3)&~fall),
            sum((pred==3)&fall),sum(fall),sum(~fall),ok.sum(),np.mean(f1s) if len(f1s) else 0,len(classes)>0]


def cube(rows):
    from scripts.run_showdown import unpack
    rows=sorted(rows,key=lambda r:r['seed'])
    names=sorted(rows[0]['points'])
    counts=[]
    for r in rows:
        if set(names)!=set(r['points']):
            raise ValueError('policy inventory differs across rooms')
        y=unpack(r['y'])
        counts.append([count(y,unpack(r['points'][name][0]),unpack(r['points'][name][1]),
                             r['points'][name][2]) for name in names])
    return names,np.asarray(counts,dtype=float)


def rivals(names):
    return np.array([i for i,name in enumerate(names) if not name.startswith('B+/')])


def solve(mean, rival, cand, ep):
    target = mean[cand]
    coords = [Q,W] if ep=='service' else [Q,W,FP]
    obj,den = (S,N) if ep!='fall' else (TP,F)
    # Policies share the same denominators in every paired room draw.
    res=linprog(-mean[rival,obj],A_ub=mean[rival][:,coords].T,b_ub=target[coords],
                A_eq=np.ones((1,len(rival))),b_eq=[1.],bounds=(0,None),method='highs')
    if not res.success:
        raise ValueError(res.message)
    return (-res.fun/target[den] if target[den] else np.nan),res.x


def mixture(names,ids,weights):
    return {names[i]:float(w) for i,w in zip(ids,weights) if w>1e-9}


def dev_mixtures(rows):
    out={}
    for arm in PRIMARY+('low_prior',):
        names,c=cube([r for r in rows if r['arm']==arm])
        avg=c.mean(0); ids=rivals(names)
        for cap in CAPS:
            for ep in ('service','fall','service_with_far'):
                _,weights=solve(avg,ids,names.index(f'B+/{cap}'),ep)
                out[f'{arm}/{cap}/{ep}']=mixture(names,ids,weights)
    return out


def ratio(a,b):
    return '' if b==0 else a/b


def intervals(worlds,ids,cand,ep,draws):
    gaps=[]
    for ix in draws:
        point=worlds[ix].mean(0)
        hull,_=solve(point,ids,cand,ep)
        obj,den=(S,N) if ep!='fall' else (TP,F)
        if point[cand,den]:
            gaps.append(point[cand,obj]/point[cand,den]-hull)
    return tuple(np.quantile(gaps,[.05/8,1-.05/8])) if gaps else ('','')


def pooled(v):
    s=v.sum(0)
    return dict(rooms=len(v),windows=int(s[N]),released=int(s[PUB]),correct=int(s[S]),
                wrong=int(s[W]),true_fall=int(s[F]),fall_hit=int(s[TP]),false_fall=int(s[FP]),
                nonfall=int(s[NEG]),paid=int(s[Q]),coverage=s[PUB]/s[N],
                accepted_accuracy=ratio(s[S],s[PUB]),public_fall_recall=ratio(s[TP],s[F]),
                fall_far=ratio(s[FP],s[NEG]),correct_all=s[S]/s[N],wrong_all=s[W]/s[N],
                queries64=s[Q]/len(v),forced_f1=ratio(s[F1],s[AV]),
                accuracy_defined_rooms=int(sum(v[:,PUB]>0)),
                mean_room_accuracy=np.mean(v[v[:,PUB]>0,S]/v[v[:,PUB]>0,PUB]) if any(v[:,PUB]>0) else '',
                zero_release_rooms=int(sum(v[:,PUB]==0)),worst_room_correct_all=min(v[:,S]/v[:,N]),
                worst_room_recall=min(v[v[:,F]>0,TP]/v[v[:,F]>0,F]) if any(v[:,F]>0) else '')


def analyze(out):
    from scripts.run_showdown import load_rows,unpack
    rows=load_rows(out/'sealed.jsonl.gz')
    dev=json.loads((out/'development_mixtures.json').read_text())
    summaries,frontier,contrasts,events,low_error,ablations = [],[],[],[],[],[]
    rng=np.random.default_rng(351129)
    idx=rng.integers(len(SEALED),size=(DRAWS,len(SEALED)))
    signs=rng.choice([-1,1],size=(32768,len(SEALED)))
    for arm in dict.fromkeys(r['arm'] for r in rows):
        batch=[r for r in rows if r['arm']==arm]
        names,worlds=cube(batch)
        avg=worlds.mean(0)
        for i,name in enumerate(names):
            summaries.append(dict(arm=arm,policy=name,**pooled(worlds[:,i])))
        for r in batch:
            p,y=unpack(r['points']['B+/8'][1]),unpack(r['y'])
            for k in np.unique(r['kind']):
                ix=np.flatnonzero(np.asarray(r['kind'])==k)
                lat=[8-r['onset'][t] for t in ix if y[t]==p[t]==3]
                events.append(dict(arm=arm,seed=r['seed'],kind=k,n=len(ix),releases=sum(p[ix]>=0),
                                   falls_issued=sum(p[ix]==3),correct=sum((p[ix]>=0)&(p[ix]==y[ix])),
                                   detected_delays_s=json.dumps(lat)))
        if arm not in PRIMARY+('low_prior',):
            continue
        ids=rivals(names)
        # Absolute chair low-error region. Cap is in labels per 64 clips.
        for cap_limit in (0,2,8):
            for wmax in (.005,.01,.02,.0345,.05,.10):
                target=avg[names.index('B+/8')].copy()
                target[[Q,W,FP]]=[cap_limit,wmax*target[N],.02*target[NEG]]
                more=np.vstack((avg,target))
                for ep in ('service_with_far','fall'):
                    best,w = solve(more,ids,len(avg),ep)
                    low_error.append(dict(arm=arm,Q=cap_limit,W=wmax,FAR=.02,endpoint=ep,
                                          envelope=best if np.isfinite(best) else '',
                                          weights=json.dumps(mixture(names,ids,w),sort_keys=True)))
        for cap in CAPS:
            cand=names.index(f'B+/{cap}')
            point=avg[cand]
            for ep in ('service','fall','service_with_far'):
                hull,weights=solve(avg,ids,cand,ep)
                obj,den=(S,N) if ep!='fall' else (TP,F)
                value=ratio(point[obj],point[den])
                fixed=dev[f'{arm}/{cap}/{ep}']
                practical=sum(avg[names.index(n)]*w for n,w in fixed.items())
                coords=[Q,W]+([FP] if ep!='service' else [])
                interval=intervals(worlds,ids,cand,ep,idx) if cap==8 and arm in PRIMARY and ep!='service_with_far' else ('','')
                frontier.append(dict(arm=arm,cap=cap,endpoint=ep,queries=point[Q],wrong_all=point[W]/64,
                                     far=ratio(point[FP],point[NEG]),candidate=value,
                                     envelope=hull if np.isfinite(hull) else '',
                                     gap=value-hull if value!='' else '',simul_low=interval[0],simul_high=interval[1],
                                     frozen_dev_mix_value=ratio(practical[obj],point[den]),
                                     frozen_dev_mix_feasible=int(all(practical[j]<=point[j]+1e-7 for j in coords)),
                                     frozen_dev_Q=practical[Q],frozen_dev_W=practical[W]/64,
                                     frozen_dev_FAR=ratio(practical[FP],point[NEG]),
                                     retrospective_weights=json.dumps(mixture(names,ids,weights),sort_keys=True)))
        if arm in PRIMARY:
            cand=names.index('B+/8')
            for key in ('frozen_same','no_queries','no_fall_head','legacy','no_edge','no_robust','mean_pool','no_order','no_resp','clean_only','block_alignment'):
                j=names.index(key)
                for metric,num,den in [('forced_f1',F1,AV),('correct_all',S,N),('public_recall',TP,F),('fall_far',FP,NEG)]:
                    diff=worlds[:,cand,num]/worlds[:,cand,den]-worlds[:,j,num]/worlds[:,j,den]
                    lo,hi=np.quantile(diff[idx].mean(1),[.025,.975])
                    ablations.append(dict(arm=arm,comparison='B+ minus '+key,endpoint=metric,
                                          difference=diff.mean(),ci_low=lo,ci_high=hi))
            family=[]
            for name in tuple(SUPERVISED)+('final_frozen','final_selftrain'):
                j=names.index(name+'/cut10')
                dif=worlds[:,cand,F1]-worlds[:,j,F1]
                obs=dif.mean()
                p=(1+np.sum(abs(signs@dif/len(dif))>=abs(obs)-1e-12))/(len(signs)+1)
                lo,hi=np.quantile(dif[idx].mean(1),[.025,.975])
                family.append(dict(arm=arm,endpoint='forced_macro_f1',control=name,gap=obs,
                                   ci_low=lo,ci_high=hi,p=p))
            ordered=sorted(family,key=lambda r:r['p'])
            prev=0
            for j,r in enumerate(ordered):
                prev=max(prev,min(1,r['p']*(len(ordered)-j)))
                r['p_holm']=prev
            contrasts.extend(family)
    write_table(out/'summary.csv',summaries)
    write_table(out/'frontier.csv',frontier)
    write_table(out/'forced_contrasts.csv',contrasts)
    write_table(out/'event_counts.csv',events)
    write_table(out/'low_error.csv',low_error)
    write_table(out/'ablations.csv',ablations)
