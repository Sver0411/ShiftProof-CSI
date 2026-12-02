"""Controlled local visibility witnesses in a white complex measurement model."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from experiments.simulator import C, FREQ, TONES, steering


def describe():
    tx=np.array([.4,.7,1.5])
    receivers=np.array([[4.8,3.4,1.1],[1.1,3.1,1.7]])
    at=np.array([2.,2.6,1.2])
    reflectors=np.array([[1.6,.45,1.25],[3.85,2.05,1.],[2.7,3.,1.65],[4.2,1.2,.85]])

    def real(a):
        return np.concatenate((a.real,a.imag),axis=0)

    def project(h, motion):
        nuisance=real(np.stack((h,1j*h,1j*TONES*h),axis=1))
        u,s,_=np.linalg.svd(nuisance,full_matrices=False)
        q=u[:,s>1.e-12*s[0]]
        d=real(motion)
        return d-q@(q.T@d)

    def at_link(rx, refl, axes, use_static=True):
        d1, d2=at-tx, at-rx
        length=lambda p: np.linalg.norm(tx-p)+np.linalg.norm(rx-p)
        mobile=.38*steering(length(at))
        h=mobile
        if use_static:
            h=h+.55*steering(length(refl))+.65*steering(np.linalg.norm(tx-rx))
        g=d1/np.linalg.norm(d1)+d2/np.linalg.norm(d2)
        derivative=(-2j*np.pi*FREQ/C)*mobile
        return project(h,derivative[:,None]*(g@axes)),g

    _,g=at_link(receivers[0],reflectors[0],np.eye(3))
    radial=g/np.linalg.norm(g)
    tangent=np.cross(radial,[0,0,1.])
    tangent/=np.linalg.norm(tangent)
    axes=np.array([radial,tangent]).T

    # Unit variance per real component sets only the illustrative scale.
    outputs=[]
    for refl in reflectors:
        a,_=at_link(receivers[0],refl,axes)
        b,_=at_link(receivers[1],refl,axes)
        outputs.append(dict(reflector_m=list(refl),one_link_sv=np.linalg.svd(a,compute_uv=False).tolist(),
                            two_views_sv=np.linalg.svd(np.vstack((a,b)),compute_uv=False).tolist(),
                            radial_norm=float(np.linalg.norm(a[:,0])),
                            tangent_norm=float(np.linalg.norm(a[:,1]))))
    null,_=at_link(receivers[0],reflectors[0],axes,False)
    assert np.linalg.norm(null)<1.e-10
    assert all(row['tangent_norm']<1.e-10 and row['two_views_sv'][1]>1.e-3 for row in outputs)
    return dict(scope='analytic derivatives at one simulated pose, artificial static spectra, unit real-component noise',
                tx_m=tx.tolist(),rx_m=receivers.tolist(),pose_m=at.tolist(),motion_axes=axes.tolist(),
                one_specular_path_projected_norm=float(np.linalg.norm(null)),placements=outputs)


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output',type=Path)
    a=p.parse_args()
    evidence=json.dumps(describe(),indent=2)+'\n'
    if a.output:
        a.output.write_text(evidence)
    else:
        print(evidence,end='')
