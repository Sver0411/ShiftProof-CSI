"""Continuous simulated signed LLTF and an independent event clock."""
from dataclasses import dataclass

import numpy as np

from experiments.showdown_rooms import geometry
from experiments.simulator import OFFSET, avatar_for, static_channel, steering

HZ = 4
SLOTS = 64*32
PHASES = (0, 8, 16, 24)
CONTINUOUS = ('continuous', 'low_snr', 'burst_loss', 'multiple_movers', 'fade', 'no_events')
PRIMARY = ('cross_room','care_events')
EVENT_TTL = 32


@dataclass
class Stream:
    iq: np.ndarray
    kind: np.ndarray
    occupied: np.ndarray
    falls: np.ndarray
    phase: int


def pulse(elapsed, duration, rise):
    return np.clip(elapsed/rise,0,1)*np.clip((duration-elapsed)/rise,0,1)


def continuous(seed, arm, *, reference=False):
    rng=np.random.default_rng([seed,6021])
    room=geometry(seed)
    device=np.random.default_rng([seed,6022])
    t=np.arange(SLOTS)/HZ
    person=avatar_for(seed,1)
    azimuth=rng.uniform(-np.pi,np.pi)
    axis=np.array([np.cos(azimuth),np.sin(azimuth),0])
    center=np.r_[rng.uniform(.38,.62,2)*room.size[:2],person.torso_height_m]
    p=np.repeat(center[None,:],SLOTS,axis=0)
    occupied=np.zeros(SLOTS,bool)
    kind=np.zeros(SLOTS,np.int8)
    visibility=np.zeros(SLOTS)
    p+=person.chest_excursion_m*np.sin(2*np.pi*person.breath_hz*t)[:,None]*axis
    falls=[]
    for start in range(0,SLOTS,256):
        segment=slice(start,min(start+256,SLOTS))
        elapsed=(np.arange(SLOTS)[segment]-start)/HZ
        early=int(rng.integers(28,61))
        late=int(rng.integers(144,190))
        occupied[start+8:start+239]=True
        kind[start+8:start+239]=1
        visibility[segment]=pulse(elapsed-1,60,2)
        kinds=[2,3,4,5,6,7]
        if arm=='no_events':
            kinds[1]=4
        for offset,k in zip((early,late),rng.choice(kinds,2,replace=False)):
            origin=start+offset
            advance=t-origin/HZ
            if k==3:
                falls.append(origin)
                recovery=np.clip((10-advance)/3,0,1)
                descent=.80*np.clip(advance/.5,0,1)*recovery
                after=np.maximum(advance-.5,0)
                wobble=.045*pulse(advance-.5,3,.25)*np.exp(-after)*np.sin(2*np.pi*1.8*after)
                p[:,2]-=descent-wobble
                p+=.55*descent[:,None]*axis
            elif k in (4,7):
                descent=(.64 if k==4 else .35)*pulse(advance,13,4)
                p[:,2]-=descent
                p+=.45*descent[:,None]*axis
            elif k in (2,5):
                g=pulse(advance,12,2)
                walk_clock=np.minimum(np.maximum(advance,0),6) if k==5 else advance
                p+=.44*(g*np.sin(2*np.pi*.20*walk_clock))[:,None]*axis
                p[:,2]+=.05*g*np.sin(2*np.pi*person.cadence_hz*walk_clock)
            else:
                decay=np.exp(-3*np.maximum(advance,0))
                p+=.1*(pulse(advance,3,.25)*decay*np.sin(2*np.pi*1.55*advance))[:,None]*axis
            kind[origin:origin+EVENT_TTL]=k

    if reference:
        room.rx=room.rx.copy()
        room.rx[:2]=[.44*room.size[0],.87*room.size[1]]
    d1,d2=(np.linalg.norm(p-end,axis=1) for end in (room.tx,room.rx))
    base=static_channel(room,rng,1)[0]
    h=base+.80*visibility[:,None]*steering(d1+d2)/(d1*d2)[:,None]**.70
    if arm=='multiple_movers':
        other=p.copy()
        other[:,0]+=.55*np.sin(.57*t+.9)
        other[:,1]+=.87*np.sin(.24*t)
        other[:,2]=1.20+.06*np.sin(2*np.pi*1.55*t)
        a,b=(np.linalg.norm(other-end,axis=1) for end in (room.tx,room.rx))
        h+=.92*steering(a+b)/(a*b)[:,None]**.70
    if arm=='fade':
        fade=pulse(t-127,132,30)+pulse(t-394,65,13)
        h*=1-.97*fade[:,None]
    snr=0 if arm=='low_snr' else 38
    noise=np.sqrt(np.mean(abs(base)**2)/(2*10**(snr/10)))
    h+=noise*(device.normal(size=h.shape)+1j*device.normal(size=h.shape))
    h*=np.exp(1j*(device.uniform(-np.pi,np.pi,(SLOTS,1))+
                    2*np.pi*device.normal(0,12e-9,(SLOTS,1))*OFFSET))
    rms=np.maximum(np.sqrt(np.mean(abs(h)**2,axis=-1,keepdims=True)),1e-9)
    h*=2**(.5*np.rint(2*np.log2(42/rms)))
    drop=device.random(SLOTS)<.018
    if arm=='burst_loss':
        for f in falls:
            drop[max(0,f-2):min(SLOTS,f+7)]=True
        for s in range(45,SLOTS,122):
            drop[s:s+6]=True
    h[drop]=0
    iq=(np.clip(np.rint(h.real),-128,127)+1j*np.clip(np.rint(h.imag),-128,127)).astype(np.complex64)
    return Stream(iq,kind,occupied,np.array(falls,dtype=int),int(device.integers(0,32)))


def opportunities(stream, phase, *, pad=True):
    """One causal phase. Prefix erasures preserve startup and terminal deadlines."""
    if not 0<=phase<32:
        raise ValueError('invalid report phase')
    left=(32-phase)%32 if pad else 0
    starts=np.arange(0,SLOTS+left-31,32)-left
    padded=np.pad(stream.iq,((left,0),(0,0)))
    h=padded[:len(starts)*32].reshape(-1,32,52)
    closes=starts+32
    truth=[]
    for clock in closes:
        if np.any((stream.falls<clock)&(stream.falls>=clock-EVENT_TTL)):
            truth.append(3)
        else:
            recent=stream.kind[max(0,clock-8):clock]
            k=int(np.argmax(np.bincount(recent,minlength=8)))
            truth.append(k if k in (0,1,2) else -1)
    return h,closes,np.asarray(truth)


def event_match(alerts, falls, occupied, refractory):
    """Greedy earliest eligible event, using caller deadlines and no labels."""
    merged=[]
    for start in sorted(set(alerts)):
        if not merged or start-merged[-1]>=refractory:
            merged.append(start)
    unseen=list(map(int,falls))
    delays=[]
    unmatched=[0,0]
    for alert in merged:
        j=next((j for j,fall in enumerate(unseen) if 0<alert-fall<=EVENT_TTL),None)
        if j is None:
            unmatched[0 if occupied[alert-1] else 1]+=1
        else:
            delays.append((alert-unseen.pop(j))/HZ)
    return dict(events=len(falls),hits=len(delays),misses=len(unseen),unmatched_occupied=unmatched[0],
                unmatched_empty=unmatched[1],occupied_slots=int(occupied.sum()),empty_slots=int((~occupied).sum()),
                delays_s=delays,alert_clocks=merged,missed_onsets=unseen)
