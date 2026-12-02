"""Recount joint-dominance and worst-room diagnostics from the frozen fresh ledger."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

import numpy as np
from scipy.optimize import linprog

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.run_champion import PRIMARY, aggregate, ledger


def evaluate(path):
    rows=ledger(path)
    arms={}
    for arm in PRIMARY:
        group=[r for r in rows if r['arm']==arm]
        totals=aggregate(group)
        candidate=totals['champion/0']
        comparators={k:v for k,v in totals.items() if not k.startswith('champion/')}
        matrix=np.array(list(comparators.values()),dtype=float)
        n, nf=candidate[:2]
        fixed=np.array([8*len(group), .08*n, .02*(n-nf)])
        exact=candidate[[2,4,6]]
        report={}
        for scope,ceilings in (('observed_cap_zero',exact),('fixed_study_ceilings',fixed)):
            # Constrain both performance coordinates and all three costs.
            limits=np.r_[ceilings,-candidate[3],-candidate[5]]
            a=np.vstack((matrix[:,[2,4,6]].T,-matrix[:,3],-matrix[:,5]))
            objective=-matrix[:,3]/n-matrix[:,5]/nf
            solved=linprog(objective,A_ub=a,b_ub=limits,
                           A_eq=np.ones((1,len(matrix))),b_eq=[1.],bounds=(0,1),method='highs')
            if not solved.success and solved.status!=2:
                raise ValueError(solved.message)
            report[scope]=dict(joint_match=bool(solved.success),query_wrong_far_ceilings=ceilings.tolist())
            if solved.success:
                report[scope].update(mixed_counts=(solved.x@matrix).tolist(),
                                     support={name:float(w) for name,w in zip(comparators,solved.x) if w>1.e-8})
        worst={}
        for name in ('champion/0','champion/8','B+/0','B+/8','final_frozen/cut4','frozen_calibrated'):
            counts=np.array([r['points'][name] for r in group])
            worst[name]=dict(correct_all=float(np.min(counts[:,3]/counts[:,0])),
                             recall=float(np.min(counts[:,5]/counts[:,1])),
                             far=float(np.max(counts[:,6]/(counts[:,0]-counts[:,1]))))
        arms[arm]=dict(candidate=candidate.tolist(),comparators=len(comparators),joint=report,worst_room=worst)
    return dict(scope='descriptive post-confirmation LP over the locked comparator menu',
                source_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),arms=arms)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    a.output.write_text(json.dumps(evaluate(ROOT/'results/champion/confirmation.jsonl.gz'),indent=2)+'\n')
