"""Track B finalist. Vectorized binary64 reference on signed, uniformly clocked CSI.

Each 8-s report uses the preceding 8-s block only for the two long breathing
coordinates. Zeros in I/Q denote unavailable tones. No labels, metadata, room
identities or simulator impairment parameters are inputs.
"""
import numpy as np

BINS = np.array([1, 2, 3, 5, 8, 11, 14])
GROUP_NAMES = tuple(f"power_bin_{k}" for k in BINS) + (
    "mean_increment_energy", "peak_increment_energy", "peak_energy_fraction")
BASE_NAMES = tuple(f"{g}_{s}" for g in ("closure", "tilt") for s in GROUP_NAMES)
FINALIST_NAMES = BASE_NAMES + (
    "power_shape_plateau_fraction", "power_shape_harmonic_fraction",
    "power_shape_variance", "power_shape_plateau_residual_variance",
    "late_minus_early_left_tilt", "late_minus_early_right_tilt",
    "burst_peak_time_fraction", "burst_width_seconds", "preburst_energy_ratio",
    "settling_energy_ratio", "burst_energy_concentration", "persistent_step_energy",
    "respiration_closure_fraction", "respiration_tilt_fraction",
    "edge_log_magnitude_rms", "edge_relative_phase_rms",
    "edge_log_magnitude_peak_increment", "edge_relative_phase_peak_increment",
    "robust_tilt_mean_increment", "robust_tilt_peak_increment",
    "robust_phase_mean_increment", "robust_phase_peak_increment",
    "anchored_innovation_mean_energy", "perpendicular_innovation_peak_energy",
    "observed_log_tilt_mad", "valid_triple_fraction", "adjacent_pair_fraction",
    "missing_slot_fraction")

def _median(a, valid):
    """Median along disjoint triples; exact midpoint for an even observed count."""
    count = valid.sum(-1)
    ordered = np.sort(np.where(valid, a, np.inf), axis=-1)
    def at(index):
        return np.take_along_axis(ordered, index[..., None], axis=-1)[..., 0]
    count = np.maximum(1, count)
    return np.where(valid.any(-1), .5*(at((count-1)//2) + at(count//2)), 0.)

def _packets(h, pooling="robust"):
    if pooling not in ("robust","mean"):
        raise ValueError("pooling must be robust or mean")
    n = len(h)
    half = h.reshape(n, 32, 2, 26)
    mag = abs(half)
    present = mag > 0
    unit = half / np.where(present, mag, 1)
    logmag = np.log(np.where(present, mag, 1))
    l, c, r = (half[..., j:j+10] for j in (0, 8, 16))
    good = (l != 0) & (c != 0) & (r != 0)
    scale = np.maximum(np.maximum(abs(l), abs(c)), abs(r))
    scale = np.where(good, scale, 1)
    a, b = (l/scale)*(r/scale), (c/scale)**2
    den = abs(a)**2 + abs(b)**2
    q = np.where(good, 2*a*b.conj()/np.where(den > 0, den, 1), 0)
    closure = q.sum(-1) / np.maximum(good.sum(-1), 1)
    m = mag / np.maximum(mag.max(-1, keepdims=True), np.finfo(float).tiny)
    p = (m*m).reshape(n, 32, 2, 2, 13).sum(-1)
    tilt = (p[..., 1] - p[..., 0]) / np.where(p.sum(-1)>0, p.sum(-1), 1)
    base = np.stack((closure[..., 0].real, closure[..., 0].imag, closure[..., 1].real,
                     closure[..., 1].imag, tilt[..., 0], tilt[..., 1]), -1)

    # D's sixteen disjoint equally spaced triples; no overlapping B triple is
    # counted towards this block's breakdown guarantee.
    l, c, r = (unit[..., j:j+8] for j in (0, 9, 18))
    ok = (l != 0) & (c != 0) & (r != 0)
    valid_counts = ok.sum(-1)
    amp = logmag[..., 18:26] - logmag[..., :8]
    ph = l*r*c.conj()**2
    robust = []
    for v in (amp, ph.real-1, ph.imag):
        med = _median(v, ok)
        d = v-med[..., None]
        if pooling == "robust":
            location = med + np.where(ok, np.clip(d, -.15, .15), 0).sum(-1)/np.maximum(valid_counts, 1)
        else:
            location = np.where(ok,v,0).sum(-1)/np.maximum(valid_counts,1)
        robust.append(location)
        if len(robust) == 1:
            mad = _median(abs(d), ok).mean(-1)
    robust = np.stack(robust, -1).reshape(n, 32, 6)

    # A's equivariant edge lift across the 50 true adjacent pairs. The first
    # valid rotated edge is a covariant fallback for a vanishing circular mean.
    edge = (unit[..., 1:]*unit[..., :-1].conj()).reshape(n, 32, 50)
    edge_ok = ((mag[..., 1:] > 1e-6*mag.max((-2,-1), keepdims=True)) &
               (mag[..., :-1] > 1e-6*mag.max((-2,-1), keepdims=True))).reshape(n,32,50)
    total = edge_ok.sum(-1)
    anchor = np.where(edge_ok, edge, 0).sum(-1)
    first = np.take_along_axis(edge, edge_ok.argmax(-1)[...,None], axis=-1)[...,0]
    anchor = np.where(abs(anchor) > 1e-5*total, anchor, first)
    relative = np.angle(edge*anchor.conj()[...,None])
    relative = np.where(relative >= np.pi, -np.pi, relative)
    relative -= np.where(edge_ok, relative, 0).sum(-1)[...,None]/np.maximum(total,1)[...,None]
    ratio = np.diff(logmag,axis=-1).reshape(n,32,50)
    edge_valid_halves = edge_ok.reshape(n,32,2,25).sum(-1)
    edges, shape = [], []
    for v in (ratio, relative):
        v = np.where(edge_ok, v, 0)
        edges.append(v.reshape(n,32,2,25).sum(-1)/np.maximum(edge_valid_halves,1))
        shape.append((v*v).sum(-1)/np.maximum(total,1))
    valid = (valid_counts >= 5).all(-1) & good.any(-1).all(-1) & (edge_valid_halves>0).all(-1)
    return base, np.concatenate(edges,-1), robust, np.stack(shape,-1), mad, valid_counts, valid

def _masked_mean(x, valid):
    return np.where(valid[...,None],x,0).sum(1) / np.maximum(valid.sum(1),1)[:,None]

def _power_shape(h, valid):
    """Best masked two-level and sinusoidal fits to six smooth power contrasts."""
    mag = abs(h)
    # Scaling before squaring extends the working range and cancels in the ratio.
    mag /= np.where(mag.max(-1,keepdims=True)>0,mag.max(-1,keepdims=True),1)
    p = mag*mag
    basis = np.cos(np.pi*(np.arange(52)+.5)[:,None]*np.arange(1,7)[None,:]/52)
    z = (p@basis)/np.where(p.sum(-1,keepdims=True)>0,p.sum(-1,keepdims=True),1)
    n = valid.sum(1)
    z = np.where(valid[...,None],z-_masked_mean(z,valid)[:,None],0)
    total = (z*z).sum((1,2))
    sums = z.cumsum(1)[:,2:29]
    left = valid.cumsum(1)[:,2:29]
    right = n[:,None]-left
    between = (sums*sums).sum(-1)*(1/np.maximum(left,1)+1/np.maximum(right,1))
    best = np.where((left>=3)&(right>=3),between,0).max(1)
    # For masked data center both regressors. This profiles out the DC term.
    t = np.arange(32)/4
    phi = 2*np.pi*(np.arange(6,17)/40)[:,None]*t
    design = np.stack((np.sin(phi),np.cos(phi)),-1)
    design = (design[None]-np.einsum('bt,ktj->bkj',valid,design)[:,:,None,:]/
              np.maximum(n,1)[:,None,None,None])*valid[:,None,:,None]
    gram = np.einsum('bkti,bktj->bkij',design,design)
    cross = np.einsum('bkti,btc->bkic',design,z)
    a,b,c = gram[:,:,0,0],gram[:,:,0,1],gram[:,:,1,1]
    det = a*c-b*b
    g,j = cross[:,:,0],cross[:,:,1]
    gain = (c*(g*g).sum(-1)-2*b*(g*j).sum(-1)+a*(j*j).sum(-1))/np.where(det>1e-6,det,1)
    harmonic = np.where(det>1e-6,gain,0).max(1)
    sufficient = (n>=8)&(total>1e-12)
    split_ratio = np.clip(best/np.maximum(total,1e-12),0,1)
    harm_ratio = np.clip(harmonic/np.maximum(total,1e-12),0,1)
    variance = total/np.maximum(n,1)
    result = np.stack((split_ratio,harm_ratio,variance,(1-split_ratio)*variance),-1)
    return np.where(sufficient[:,None],result,0)

def _head(h, pooling="robust"):
    base, edges, robust, shape, mad, counts, valid = _packets(h, pooling)
    n = len(h)
    observed = valid.sum(1)
    pairs = valid[:,1:] & valid[:,:-1]
    npairs = np.maximum(pairs.sum(1), 1)
    centered = np.where(valid[...,None],base-_masked_mean(base,valid)[:,None],0)
    f = np.fft.rfft(centered, n=64, axis=1)
    result = np.zeros((n,48))
    step = np.diff(base,axis=1)**2*pairs[...,None]
    power = abs(f[:,2*BINS])**2 / np.maximum(observed,1)[:,None,None]**2
    for start, group in ((0,slice(0,4)), (10,slice(4,6))):
        result[:,start:start+7] = power[:,:,group].sum(-1)
        inc = step[:,:,group].sum(-1)
        peak, total = inc.max(1), inc.sum(1)
        result[:,start+7:start+10] = np.stack(
            (total/npairs,peak,np.divide(peak,total,where=total>1e-12,out=np.zeros(n))), -1)

    a, b = valid[:,:8].any(1), valid[:,24:].any(1)
    result[:,20:24] = _power_shape(h,valid)
    result[:,24:26] = (_masked_mean(base[:,24:,4:],valid[:,24:]) -
                        _masked_mean(base[:,:8,4:],valid[:,:8])) * (a & b)[:,None]
    inc = step.sum(-1)
    peak, total = inc.max(1), inc.sum(1)
    # Relative tie rule for quantized/symmetric bursts makes timestamp reproducible.
    peak_i = (inc >= peak[:,None]*(1-1e-5)).argmax(1)
    ids = np.arange(31)
    dist = ids[None,:] - peak_i[:,None]
    active = (inc >= .25*peak[:,None]) & pairs
    left = np.max(np.where((dist<0) & ~active, ids, -1),axis=1)
    right = np.min(np.where((dist>0) & ~active, ids, 31),axis=1)
    scale = np.where(peak>1e-12,peak,1)
    result[:,26] = (peak_i+1)/31
    result[:,27] = (right-left-1)/4
    for col, region in ((28,(dist>=-4)&(dist<0)),(29,(dist>=2)&(dist<=5))):
        mask = pairs & region
        result[:,col] = np.where(mask,inc,0).sum(1) / np.maximum(1,mask.sum(1)) / scale
    result[:,30] = np.where(abs(dist)<=2,inc,0).sum(1)/np.where(total>0,total,1)
    t = np.arange(32)[None,:] - (peak_i[:,None]+1)
    pre, post = valid & (t>=-4) & (t<0), valid & (t>=2) & (t<=5)
    change = _masked_mean(base,post)-_masked_mean(base,pre)
    result[:,31] = np.sum(change**2,axis=1)*pre.any(1)*post.any(1)
    result[:,26:32] *= (peak>1e-12)[:,None]
    result[:,34:36] = np.sqrt(_masked_mean(shape,valid))
    estep = np.diff(edges,axis=1).reshape(n,31,2,2)**2
    result[:,36:38] = (estep.sum(-1)*pairs[...,None]).max(1)
    robuststep = np.diff(robust.reshape(n,32,2,3),axis=1)**2 * pairs[:,:,None,None]
    for j,v in ((38,robuststep[:,:,:,0].sum(2)),(40,robuststep[:,:,:,1:].sum((2,3)))):
        result[:,j] = v.sum(1)/npairs
        result[:,j+1] = v.max(1)

    # Anchored rank-one static-shape model (shared half-band log tilt). Project
    # before updating; visibility loss or a coherent abrupt B step pauses tracking.
    anchor = robust[np.arange(n), valid.argmax(1)]
    coeff = np.zeros(n)
    for t in range(32):
        residual = (robust[:,t]-anchor).copy()
        residual[:,[0,3]] -= coeff[:,None]
        axial = .5*(residual[:,0]+residual[:,3])
        energy = (residual*residual).sum(-1)
        result[:,42] += np.where(valid[:,t],energy,0)/np.maximum(observed,1)
        residual[:,[0,3]] -= axial[:,None]
        result[:,43] = np.maximum(result[:,43], np.where(valid[:,t],(residual**2).sum(-1),0))
        update = valid[:,t] & (mad[:,t]<=.5)
        if t:
            update &= pairs[:,t-1] & (inc[:,t-1]<=.025)
        coeff += np.where(update, .125*np.clip(axial,-.25,.25), 0)

    result[:,44] = np.where(valid,mad,0).sum(1)/np.maximum(observed,1)
    result[:,45] = counts.sum((1,2))/(16*32)
    result[:,46] = pairs.sum(1)/31
    result[:,47] = 1-observed/32
    energy = (centered**2).sum(1)
    return result, (f[:,3:7],energy,observed)

def _long(prev, curr):
    # Combine per-block demeaned quadratures (the shared k=4,6 equal the
    # short 32-point bins 2 and 3). Parseval with the conjugate pair factor.
    spec1, e1, n1 = prev
    spec2, e2, n2 = curr
    power = abs(spec1+np.array([-1,1,-1,1])[None,:,None]*spec2)**2
    out = []
    for g in (slice(0,4),slice(4,6)):
        den = 32*(e1[:,g]+e2[:,g]).sum(1)
        ok = (n1>=16) & (n2>=16) & (den>1e-12)
        out.append(np.divide(power[:,:,g].sum((1,2)),den,out=np.zeros(len(den)),where=ok))
    return np.stack(out,-1)

def _batch(h):
    h = np.asarray(h, dtype=np.complex128)
    if h.ndim<2 or h.shape[-2:]!=(32,52) or not np.isfinite(h).all():
        raise ValueError("expected finite (...,32,52) complex CSI")
    return h.reshape(-1,32,52), h.shape[:-2]

def finalist_features(h, previous=None):
    """Independent reports with optional matching batch of immediately previous blocks."""
    h, shape = _batch(h)
    result, data = _head(h)
    if previous is not None:
        previous, previous_shape = _batch(previous)
        if shape!=previous_shape:
            raise ValueError("history must match report batch")
        result[:,32:34] = _long(_head(previous)[1],data)
    return result.reshape(shape+(48,))

def sequence_features(h, pooling="robust"):
    """One session in chronological order; call separately for recording boundaries."""
    h, shape = _batch(h)
    if len(shape)!=1:
        raise ValueError("expected (windows,32,52)")
    result, data = _head(h, pooling)
    if len(h)>1:
        result[1:,32:34] = _long(tuple(a[:-1] for a in data),tuple(a[1:] for a in data))
    return result
