"""Execute packet parity, ordering and controlled bistatic observability witnesses."""
import argparse
import ctypes
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.finalist_features import FINALIST_NAMES, _packets, finalist_features, sequence_features
from experiments.simulator import FREQ, C, simulate, steering

def _native(frames, folder):
    lib = folder/'features.so'
    subprocess.run(['cc','-std=c11','-O2','-Wall','-Wextra','-Werror','-shared','-fPIC',
                    '-I',str(ROOT/'native'),str(ROOT/'native/finalist_features.c'),
                    str(ROOT/'tests/finalist_feature_bridge.c'),'-lm','-o',str(lib)],check=True)
    dll = ctypes.CDLL(str(lib))
    fn = dll.bf_test_sequence
    ptr = ctypes.c_void_p
    fn.argtypes = (ptr,ctypes.c_uint,ptr)
    iq = np.ascontiguousarray(frames,dtype=np.complex64)
    out = np.zeros((len(iq),48),dtype=np.float32)
    assert dll.bf_test_invalid()
    assert fn(iq.ctypes.data,len(iq),out.ctypes.data)
    return out

def geometry():
    """Same link, identical motion magnitude and gain, controlled direction and static placement."""
    tx=np.array([.4,.7,1.5])
    rx=np.array([4.8,3.4,1.1])
    at=np.array([2.,2.6,1.2])
    def length(p):
        return np.linalg.norm(p-tx,axis=-1)+np.linalg.norm(p-rx,axis=-1)
    grad=(at-tx)/np.linalg.norm(at-tx)+(at-rx)/np.linalg.norm(at-rx)
    radial=grad/np.linalg.norm(grad)
    tangent=np.cross(radial,[0.,0.,1.])
    tangent/=np.linalg.norm(tangent)
    gradients={}
    output=[]
    displacement=.005
    for name,d in [('radial',radial),('tangent',tangent)]:
        gradients[name]={'analytic':float(grad@d),
                         'central_difference':float((length(at+1e-4*d)-length(at-1e-4*d))/2e-4),
                         'five_mm_path_change_m':float(length(at+displacement*d)-length(at))}
        ramp = np.linspace(0,displacement,32)
        mobile=.38*steering(length(at+ramp[:,None]*d))
        for i,refl in enumerate(([1.6,.45,1.25],[3.85,2.05,1.],
                                 [2.70,3.0,1.65],[4.2,1.2,.85])):
            static=.55*steering(length(np.array(refl)))+.65*steering(np.linalg.norm(tx-rx))
            v=finalist_features(mobile+static)
            output.append({'direction':name,'reflector':list(refl),'closure_peak_increment':float(v[8]),
                           'tilt_peak_increment':float(v[18])})
    assert abs(gradients['tangent']['analytic'])<1e-12
    assert abs(gradients['tangent']['central_difference'])<1e-7
    assert abs(gradients['radial']['central_difference']-gradients['radial']['analytic'])<1e-7
    assert max(x['tilt_peak_increment'] for x in output[4:])<max(x['tilt_peak_increment'] for x in output[:4])
    return {'tx':tx.tolist(),'rx':rx.tolist(),'mobile_start':at.tolist(),'direction':gradients,'sweep':output}

def audit():
    rng=np.random.default_rng(63175)
    h=simulate(7011,'source',np.tile(np.arange(4),16),209)
    quant=(np.clip(np.rint(h.real*75),-127,127)+1j*np.clip(np.rint(h.imag*75),-127,127)).astype(np.complex64)
    # Corrupted independent tone, impulse, and long-gap replay in original order.
    corrupt=quant.copy()
    corrupt[:,8:17]=0
    corrupt[:,5,::6]=100-110j
    corrupt[:,21]=rng.integers(-127,128,(len(h),52))+1j*rng.integers(-127,128,(len(h),52))
    static=np.repeat(rng.integers(-30,31,(16,1,52))+
                     1j*rng.integers(-30,31,(16,1,52)),32,axis=1)
    cases=np.concatenate([quant,corrupt,static,np.zeros((2,32,52))]).astype(np.complex64)
    with tempfile.TemporaryDirectory() as f:
        got=_native(cases,Path(f))
    ref=sequence_features(cases)
    error=abs(got-ref)
    maxima=error.max(0)
    if not np.allclose(ref,got,rtol=5e-5,atol=1.5e-5):
        i,j=np.unravel_index(np.argmax(error/(1.5e-5+5e-5*abs(ref))),ref.shape)
        raise AssertionError((i,FINALIST_NAMES[j],ref[i,j],got[i,j],maxima))
    assert np.allclose(ref[1:9,32:34],finalist_features(cases[1:9],cases[:8])[:,32:34])
    assert np.all(ref[0,32:34]==0)
    assert np.all(got[-17:-2,32:34]==0)
    assert np.all(got[-18:,20:24]==0)
    sparse=cases[:1].copy()
    sparse[:,7:]=0
    assert np.all(finalist_features(sparse)[:,20:24]==0)
    assert 0 <= ref[:,20:22].min() and ref[:,20:22].max() <= 1
    assert np.all(ref[:,22]>=ref[:,23])

    h=np.asarray(h,dtype=np.complex128)
    tones=np.r_[np.arange(-26,0),np.arange(1,27)]
    g=np.exp(rng.uniform(-2,2,(*h.shape[:2],1)))
    phase=rng.uniform(-np.pi,np.pi,(*h.shape[:2],1))
    slope=rng.uniform(-np.pi,np.pi,(*h.shape[:2],1))
    nuisance=sequence_features(h*g*np.exp(1j*(phase+tones*slope)))
    delta=abs(sequence_features(h)-nuisance).max()
    assert delta<2e-10, delta

    # Same order-free powers, opposite signed early/late coordinates.
    full=quant[~np.any(np.all(quant==0,axis=2),axis=1)]
    original,rev=finalist_features(full),finalist_features(full[:,::-1])
    spectrum_difference=abs(rev[:,:20]-original[:,:20]).max()
    sign_difference=abs(rev[:,24:26]+original[:,24:26]).max()
    assert spectrum_difference<2e-12 and sign_difference<2e-12
    assert np.max(abs(original[:,24:26]-rev[:,24:26]))>1e-3

    # Two distinct constant observations separated solely by an erasure.
    gap=np.zeros((32,52),complex)
    gap[:12],gap[20:]=quant[0,3],quant[4,9]
    v=finalist_features(gap)
    assert max(v[[7,8,17,18,36,37,38,39,40,41]])==0
    assert v[47]==.25 and np.isclose(v[46],22/31)
    t=np.arange(64)/4
    def breathing(f):
        waves=np.ones((64,52))
        waves[:,13:26]+= .14*np.sin(2*np.pi*f*t)[:,None]
        return sequence_features(waves.reshape(2,32,52))[-1,33]
    # Positive per-tone powers with a prescribed spatial cosine and either
    # two levels or a single temporal harmonic. Their packet energy is constant.
    spatial=np.cos(np.pi*(np.arange(52)+.5)/52)
    phase=np.sin(2*np.pi*.275*t[:32])
    def shaped(level):
        return finalist_features(np.sqrt(1+.35*level[:,None]*spatial[None,:]))
    two_level=shaped(np.where(t[:32]<3.75,-1.,1.))
    harmonic=shaped(phase)
    assert np.isclose(two_level[20],1) and two_level[23]<1e-12
    assert np.isclose(harmonic[21],1) and harmonic[20]<.3
    resp,off=breathing(.25),breathing(.875)
    assert resp>.95 and off<.03

    # D's breakdown witness evaluated on this implementation of the log tilt
    # block. At most 3 of 8 exceptional triples: median remains zero and the
    # trimmed correction is at most 3*.15/8. Four identical outliers move it.
    replacements=[]
    for bad in [3,4]:
        h0=np.ones((1,32,52),complex)
        h0[:,:,18:18+bad]=np.exp(20.)
        z=_packets(h0)[2]
        replacements.append(float(z[0,0,0]))
    assert replacements[0]<.057 and replacements[1]>9

    return {'schema':1,'parity_windows':len(ref),'coordinates':48,'allclose_rtol':5e-5,
            'allclose_atol':1.5e-5,'max_abs_error':float(maxima.max()),
            'per_coordinate_max':dict(zip(FINALIST_NAMES,map(float,maxima))),
            'two_level_explained':float(two_level[20]),'harmonic_explained':float(harmonic[21]),
            'sinusoid_two_level_explained':float(harmonic[20]),'constant_shape_zero':True,
            'insufficient_shape_slots_zero':True,'full_16s_history_parity':True,'nuisance_max_abs_error':float(delta),
            'reversal_windows':len(full),'reversal_order_free_delta':float(spectrum_difference),
            'reversal_sign_sum_error':float(sign_difference),
            'reversal_signed_max_change':float(abs(original[:,24:26]-rev[:,24:26]).max()),
            'erasure_crossing_increment':float(v[7]),'respiration_0.25_Hz_fraction':float(resp),
            'control_0.875_Hz_fraction':float(off),'three_four_replacements':replacements,
            'bistatic_sensitivity':geometry()}

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--output',type=Path)
    args=p.parse_args()
    evidence=json.dumps(audit(),indent=2,allow_nan=False)+'\n'
    if args.output:
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(evidence)
    else:
        print(evidence,end='')
