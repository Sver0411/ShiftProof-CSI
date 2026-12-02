"""Causal 64-window controller. Only the broker at the end of this file owns truth."""
from dataclasses import dataclass, fields
from pathlib import Path
import math
import secrets

import numpy as np
from experiments import boosted_heads


DIM, HORIZON, MAX_CAP, DELAY = 48, 64, 24, 3
U32 = 0xffffffff
F = np.float32
MODES = {"none": 0, "disagreement": 1, "uniform": 2, "timed": 3}


def _matrix(x):
    a = np.asarray(x, dtype=np.float32)
    if a.ndim != 2 or a.shape[1] != DIM or not np.isfinite(a).all():
        raise ValueError("expected finite (n,48) feature matrix")
    return a


def _quality_coordinates(x):
    # High-bin closure floor, dispersion and actually observed masks. The
    # simulator's SNR, activity, location and receiver identity never enter.
    floor = x[..., 4:7].min(-1)
    return np.stack((np.ones_like(floor), np.log1p(1.e5 * np.maximum(floor, 0)),
                     np.log1p(8 * np.maximum(x[..., 44], 0)), 1-x[..., 45],
                     1-x[..., 46], x[..., 47]), axis=-1)


def _ridge(x, y, penalty, sample_weight=None):
    w = np.ones(len(x)) if sample_weight is None else sample_weight
    design = np.column_stack((np.ones(len(x)), x)).astype(np.float64)
    gram = (design.T * w) @ design
    gram.flat[::len(gram)+1] += penalty * w.sum()
    gram[0, 0] -= penalty * w.sum()
    return np.linalg.solve(gram, (design.T * w) @ y)


def _rep_mask(rep):
    mask = np.ones(DIM, dtype=bool)
    slices = {"all": slice(0, 0), "no_edge": slice(34, 38), "no_robust": slice(38, 44),
              "legacy": slice(20, DIM), "no_order": slice(20, 32), "no_resp": slice(32, 34)}
    mask[slices[rep]] = False
    return mask


def _upper_cut(values, max_fraction):
    # Strictly above all but floor(alpha*n) negatives. nextafter preserves C
    # tie semantics when several hard negatives have exactly the same score.
    values = np.sort(np.asarray(values, dtype=np.float32))
    if not len(values):
        return F(1e6)
    k = int(math.floor(max_fraction * len(values)))
    return np.nextafter(values[-1-k], F(np.inf))


@dataclass
class Model:
    unit: np.ndarray
    mean: np.ndarray
    scale: np.ndarray
    anchor: np.ndarray
    variance: np.ndarray
    weight: np.ndarray
    bias: np.ndarray
    quality_weight: np.ndarray
    quality_cut: float
    unavailable_cut: float
    shift_cut: float
    activity_cut: np.ndarray
    fall_cut: float
    class_fall_cut: float
    noise: int
    feature_names: tuple
    representation: str
    tree_dims: np.ndarray = None
    tree_cuts: np.ndarray = None
    tree_leaves: np.ndarray = None
    block_groups: tuple = ()
    block_cov: tuple = ()

    def normalized(self, x):
        return np.clip((np.arcsinh(x / self.unit) - self.mean) * self.scale, -6, 6)

    def quality(self, x):
        q = _quality_coordinates(x) @ self.quality_weight
        available = (x[..., 45] >= .4) & (x[..., 46] >= .22) & (x[..., 47] <= .55) & (q <= self.unavailable_cut)
        return q, available, ((q > self.quality_cut) & bool(self.noise)).astype(int)

    def logits(self, z, expert):
        basis = np.concatenate([z, np.abs(z)], axis=-1)
        w = self.weight.reshape(2, 6, 2*DIM)
        if np.ndim(z) == 1:
            logits = w[expert] @ basis + self.bias[expert]
            if expert == 0 and self.tree_dims is not None:
                scores = boosted_heads.predict(z, self.tree_dims, self.tree_cuts, self.tree_leaves)[0]
                logits = F(.2)*logits + F(.8)*scores
            return logits
        out = np.empty((len(z), 6), dtype=np.float32)
        for e in (0, 1):
            use = expert == e
            if use.any():
                out[use] = basis[use] @ w[e].T + self.bias[e]
        use = expert == 0
        if use.any() and self.tree_dims is not None:
            scores = boosted_heads.predict(z[use], self.tree_dims, self.tree_cuts, self.tree_leaves)
            out[use] = F(.2)*out[use] + F(.8)*scores
        return out

    def score(self, x):
        x = _matrix(x)
        q, available, e = self.quality(x)
        logits = self.logits(self.normalized(x), e)
        order = np.sort(logits[:, :4], axis=1)
        ar = np.argmax(logits[:, :4], axis=1)
        activity = np.argmax(logits[:, :3], axis=1)
        fall = F(.65)*logits[:, 4] + F(.35)*logits[:, 5]
        return dict(raw=np.where(fall >= .5, 3, activity), activity_raw=ar,
                    confidence=order[:, -1]-order[:, -2], activity_score=order[:, -1]-order[:, -2],
                    fall_score=fall, short_score=logits[:,4], long_score=logits[:,5],
                    class_fall_score=logits[:,3] - logits[:,:3].max(axis=1),
                    available=available, quality=q, expert=e)

    def to_dict(self):
        return {f.name: (getattr(self, f.name).tolist() if isinstance(getattr(self, f.name), np.ndarray)
                         else getattr(self, f.name).item() if isinstance(getattr(self, f.name), np.generic)
                         else getattr(self, f.name)) for f in fields(self)}

    @classmethod
    def from_dict(cls, mapping):
        d = dict(mapping)
        for k in ("unit", "mean", "scale", "anchor", "variance", "weight", "bias", "quality_weight"):
            d[k] = np.asarray(d[k], dtype=np.float32)
        d["activity_cut"] = np.broadcast_to(d["activity_cut"], (3,)).astype(F).copy()
        for key, dtype in (("tree_dims",np.uint8),("tree_cuts",np.int16),("tree_leaves",np.int8)):
            if d.get(key) is not None:
                d[key] = np.asarray(d[key], dtype=dtype)
        return cls(**d)

    def header(self, path):
        def literal(value):
            if np.ndim(value):
                return "{" + ",".join(literal(v) for v in value) + "}"
            if isinstance(value, (int,np.integer)):
                return str(int(value))
            return float(value).hex() + "f"
        lines = ['#ifndef BF_FINAL_MODEL_H', '#define BF_FINAL_MODEL_H',
                 '#include "final_controller.h"', 'static const bf_model bf_source_model = {']
        for f in fields(self):
            if f.name not in ("feature_names", "representation", "noise", "block_groups", "block_cov"):
                value = getattr(self, f.name)
                if value is not None:
                    lines.append("    ." + f.name + "=" + literal(value) + ",")
        lines.append("    .has_trees=" + str(int(self.tree_dims is not None)) + ",")
        lines += ["    .noise=" + str(self.noise), "};", "#endif", ""]
        Path(path).write_text("\n".join(lines))


def fit_model(clean_x, clean_y, noise_x, noise_y, cal_x, cal_y, feature_names,
              *, representation="all", noise=True):
    """Fit on labeled source rooms, choose operating points on separate rooms.

    Known activities are 0..3. Label -1 contributes to fall negatives and
    selective calibration. No target rows are used. Both experts use the same
    six readouts and basis, with separate supervised weights.
    """
    clean, noisy, cal = map(_matrix, (clean_x, noise_x, cal_x))
    yc, yn, yv = (np.asarray(y, dtype=int) for y in (clean_y, noise_y, cal_y))
    for x, y in ((clean,yc), (noisy,yn), (cal,yv)):
        if len(x) != len(y) or not len(y) or np.any((y < -1) | (y > 3)):
            raise ValueError("expected aligned source labels -1..3")
    if len(feature_names) != DIM:
        raise ValueError("feature name count must match the 48-coordinate ABI")
    if not np.array_equal(np.unique(yc[yc >= 0]), np.arange(4)):
        raise ValueError("each known class needs clean source training examples")

    mask = _rep_mask(representation)
    # Standardize in an immutable, signed log-like source chart. Fixed positive
    # units handle mixed signed differences, fractions and tiny spectral powers.
    unit = np.maximum(np.quantile(np.abs(clean), .60, axis=0), 1.e-7).astype(F)
    log = np.arcsinh(clean / unit)
    mean = log.mean(0, dtype=np.float64).astype(F)
    scale = (mask / np.maximum(log.std(0, dtype=np.float64), .12)).astype(F)
    qx = _quality_coordinates(np.concatenate([clean,noisy]))
    qw = _ridge(qx[:,1:], np.r_[np.zeros(len(clean)), np.ones(len(noisy))], .003).astype(F)
    qclean, qnoise = np.split(qx @ qw, [len(clean)])
    route = F(np.quantile(qclean, .90))
    unavailable = F(max(np.quantile(qclean,.995), np.quantile(qnoise,.98)))
    m = Model(unit, mean, scale, np.zeros(DIM,F), np.ones(DIM,F),
              np.zeros((2,6,2,DIM),F), np.zeros((2,6),F), qw, route, unavailable,
              F(2), np.full(3,.2,F), F(.5), F(0), int(noise), tuple(feature_names), representation)
    # Long and transient fall estimators have disjoint time summaries. A
    # representation with no transient branch explicitly uses its long score.
    short_mask = np.zeros(DIM, bool)
    short_mask[20:32] = True
    short_mask[34:44] = True
    long_mask = np.zeros(DIM, bool)
    long_mask[:20] = True
    long_mask[32:34] = True
    short_mask &= mask
    if not short_mask.any():
        short_mask = long_mask.copy()
    for e, (samples, y) in enumerate(((clean, yc),
                                  (np.concatenate([clean,noisy]),np.r_[yc,yn]))):
        z = m.normalized(samples)
        for which, support in [(range(4), mask), ([4], short_mask), ([5], long_mask)]:
            inds = np.flatnonzero(support & mask)
            activity = len(which) == 4
            use = y >= 0 if activity else np.ones(len(y),bool)
            labels = y[use]
            if activity:
                target = np.eye(4)[labels]
                w = 1 / np.bincount(labels, minlength=4)[labels]
            else:
                target = (labels==3).astype(float)
                # Equal binary training prior makes .5 a fixed candidate level.
                w = 1 / np.where(labels == 3, (labels==3).sum(), (labels!=3).sum())
            a = z[use][:,inds]
            coef = _ridge(np.concatenate([a, np.abs(a)], axis=1), target, .04, w)
            for j, k in enumerate(which):
                v = coef[:,j] if activity else coef
                m.bias[e,k] = v[0]
                m.weight[e,k,0,inds] = v[1:1+len(inds)]
                m.weight[e,k,1,inds] = v[1+len(inds):]

    m.tree_dims, m.tree_cuts, m.tree_leaves = boosted_heads.fit(
        m.normalized(clean), yc, [mask, short_mask & mask, long_mask & mask])
    s = m.score(cal)
    neg = yv != 3
    # One common denominator includes unavailable and all hard negatives.
    for key, attr in (("fall_score","fall_cut"), ("class_fall_score","class_fall_cut")):
        scores = np.where(s["available"], s[key], F(-1e5))
        setattr(m, attr, max(F(.5 if key=="fall_score" else 0), _upper_cut(scores[neg], .015)))
    falls = s["available"] & (s["fall_score"] >= m.fall_cut)
    eligible = s["available"] & ~falls & (s["activity_raw"] != 3)
    # Each activity has its own source-held confidence scale. The three grids
    # are chosen on calibration rooms; every release on label -1 counts wrong.
    # Optimize total correct subject to >=80% pooled issued-label accuracy.
    # A .65 per-class empirical floor limits subsidy from easy walking clips.
    candidates = []
    for k in range(3):
        pool = eligible & (s["activity_raw"] == k)
        cuts = np.r_[0, np.linspace(.025,1.,40),1e6].astype(F)
        options = set()
        for c in cuts:
            release = pool & (s["confidence"] >= c)
            n = int(release.sum())
            correct = int(np.sum(release & (yv == k)))
            if correct >= .65*n:
                options.add((correct,n-correct,float(c)))
        candidates.append(sorted(options))
    fall_correct = int(np.sum(falls & (yv==3)))
    fall_wrong = int(falls.sum()) - fall_correct
    best = None
    import itertools
    for opts in itertools.product(*candidates):
        nc = fall_correct + sum(o[0] for o in opts)
        nw = fall_wrong + sum(o[1] for o in opts)
        cuts = tuple(o[2] for o in opts)
        if nc >= .80*(nc+nw):
            # Higher thresholds resolve identical calibration counts conservatively.
            key = (nc,-nw,cuts)
            if best is None or key > best:
                best = key
    m.activity_cut = np.array(best[2] if best else [1e6]*3,dtype=F)
    clean_scores = m.score(clean)
    ok = clean_scores["available"] & (qclean <= route) & (clean_scores["fall_score"] < .45) & (clean_scores["activity_raw"] != 3)
    if ok.sum() >= 8:
        z = m.normalized(clean[ok])
        m.anchor = z.mean(0,dtype=np.float64).astype(F)
        m.variance = np.maximum(z.var(0,dtype=np.float64), .16).astype(F)
        # Pick two physically grouped pairs using only clean, eligible source
        # rows. Correlation ranking is frozen before calibration is tested.
        candidates = [(0,1),(4,5),(10,11),(16,17),(20,21),(24,25),(26,27),(38,39),(42,43)]
        ranked = []
        for pair in candidates:
            if not mask[list(pair)].all():
                continue
            cov = np.cov(z[:,list(pair)].T, bias=True)
            if min(np.diag(cov)) < .04:
                continue
            corr = abs(cov[0,1])/np.sqrt(cov[0,0]*cov[1,1])
            ranked.append((corr, pair, cov))
        best = sorted(ranked,key=lambda item: (-item[0],item[1]))[:2]
        m.block_groups = tuple(pair for _,pair,_ in best)
        m.block_cov = tuple(cov.tolist() for _,_,cov in best)
    m.shift_cut = F(np.quantile(np.sqrt(np.mean(m.normalized(clean)**2, axis=1)), .95))
    return m


def _next(state):
    state ^= (state << 13) & U32
    state ^= state >> 17
    return (state ^ ((state << 5) & U32)) & U32


def _fall(logits, weight):
    return F(weight*logits[4] + (F(1)-weight)*logits[5])


class Controller:
    """Deployment state; its only supervised input is an identified paid reply."""
    def __init__(self, model, cap=8, seed=1, align=True, fall_head=True, query="disagreement", epoch=1, audit_seed=None):
        if not 0 <= cap <= MAX_CAP or not 0 < epoch <= U32:
            raise ValueError("cap must be 0..24 and epoch must be positive uint32")
        self.model, self.cap, self.epoch = model, int(cap), int(epoch)
        self.align, self.fall_head, self.query_mode = bool(align), bool(fall_head), MODES[query]
        self.block = align == "block"
        self.cross = [cov[0][1]+model.anchor[a]*model.anchor[b]
                      for (a,b),cov in zip(model.block_groups,model.block_cov)]
        self.active_rng = (int(seed) & U32) or 1
        self.audit_rng = ((secrets.randbits(32) if audit_seed is None else int(audit_seed)) & U32) or 1
        self.reserve = min(self.cap, 1 if cap < 4 else 2) if self.query_mode else 0
        self.mean = model.anchor.copy()
        self.second = model.variance + self.mean*self.mean
        self.generation, self.prev_quality, self.streak = 1, -1, 0
        self.windows = self.active = self.audit = self.updates = 0
        self.public_labels, self.requests = [], []
        self._reset_evidence()

    def _reset_evidence(self):
        self.wrong, self.correct, self.last = [0]*4, [0]*4, [0]*4
        self.short_votes = self.long_votes = self.last_vote = 0

    def _ticket(self, window, kind, probability, prediction, short_fall=0, long_fall=0):
        req = dict(id=len(self.requests)+1, epoch=self.epoch, window=window, kind=kind,
                   probability=float(probability), predicted=int(prediction), generation=self.generation,
                   short_fall=int(short_fall), long_fall=int(long_fall), answered=False, label=None)
        self.requests.append(req)
        return req

    def step(self, features):
        x = _matrix(np.asarray(features).reshape(1,-1))[0]
        q, available, expert = self.model.quality(x)
        z = self.model.normalized(x)
        return self._step(z, self.model.logits(z, expert), q, available, expert)

    def _step(self, z, source_logits, q, available, expert):
        m, i = self.model, self.windows
        if i >= HORIZON:
            raise ValueError("start a new epoch after 64 windows")
        shift = F(np.sqrt(np.mean(z*z)))
        band = 2 if not available else int(q > m.quality_cut)
        self.streak = self.streak + 1 if shift > m.shift_cut else 0
        if (self.prev_quality >= 0 and band != self.prev_quality) or self.streak == 3:
            self.generation += 1
            self._reset_evidence()
        self.prev_quality = band
        for k in range(4):
            if i-self.last[k] >= 12:
                self.wrong[k] = self.correct[k] = 0
        if i-self.last_vote >= 12:
            self.short_votes = self.long_votes = 0
        w = F(.85 if self.short_votes >= 2 else .45 if self.long_votes >= 2 else .65)
        unaligned = _fall(source_logits, w)
        aligned = self.align and band == 0 and self.updates >= 4
        if aligned:
            var = np.maximum(self.second - self.mean*self.mean, F(.04))
            ratio = np.clip(np.sqrt(var/m.variance), F(.75), F(1.5))
            offset = F(.5)*np.clip(self.mean-m.anchor,F(-1.3),F(1.3))
            a = m.anchor + (z-m.anchor-offset)/(F(.5) + F(.5)*ratio)
            if self.block and self.updates >= 8:
                for k, ((j,l),cov) in enumerate(zip(m.block_groups,m.block_cov)):
                    cross = self.cross[k] - self.mean[j]*self.mean[l]
                    target = np.array([[var[j],cross],[cross,var[l]]])
                    if np.linalg.eigvalsh(target)[0] < .02:
                        continue
                    src = np.asarray(cov)+.12*np.eye(2)
                    target += .12*np.eye(2)
                    eig, basis = np.linalg.eigh(src)
                    root = (basis*np.sqrt(eig)) @ basis.T
                    inv = (basis/np.sqrt(eig)) @ basis.T
                    eig, basis = np.linalg.eigh(root @ target @ root)
                    ot = inv @ ((basis*np.sqrt(np.maximum(eig,0)))@basis.T) @ inv
                    eig, basis = np.linalg.eigh(ot)
                    inverse_map = (basis/(.5+.5*np.clip(eig,.75,1.5))) @ basis.T
                    idx = [j,l]
                    a[idx] = m.anchor[idx]+inverse_map @ (z[idx]-m.anchor[idx]-offset[idx])
            logits = m.logits(a,expert)
        else:
            logits = source_logits
        activity = int(np.argmax(logits[:4]))
        nonfall = int(np.argmax(logits[:3]))
        confidence = F(np.sort(logits[:4])[-1] - np.sort(logits[:4])[-2])
        binary = max(unaligned, _fall(logits,w))
        fall_score = binary if self.fall_head else F(logits[3]-logits[nonfall])
        raw = (3 if binary >= .5 else nonfall) if self.fall_head else activity
        fall_cut = m.fall_cut if self.fall_head else m.class_fall_cut
        def penalty(k):
            return F(.045)*min(3,max(0,self.wrong[k] - self.correct[k]//2))
        if not available:
            public = -2
        elif fall_score >= F(fall_cut + penalty(3)):
            public = 3
        elif activity != 3 and confidence >= F(m.activity_cut[activity] + penalty(activity)):
            public = activity
        else:
            public = -1
        short, long = logits[4], logits[5]
        disagree = bool((short >= .5) != (long >= .5))
        updated = self.align and band == 0 and binary < .45 and raw != 3 and activity != 3
        if updated:
            if self.block:
                for k,(j,l) in enumerate(m.block_groups):
                    self.cross[k] += .0625*(z[j]*z[l]-self.cross[k])
            self.mean += (z - self.mean) * F(.0625)
            self.second += (z*z - self.second) * F(.0625)
            self.updates += 1

        remaining = self.cap-self.reserve-self.active
        horizon = HORIZON-DELAY-i
        p = F(0)
        if self.query_mode and remaining > 0 and horizon > 0:
            if self.query_mode == 3:
                p = F(i * (self.cap-self.reserve)//(HORIZON-DELAY) >= self.active)
            elif self.query_mode == 2:
                p = F(min(1,remaining/horizon))
            else:
                # Reserve exploration support; favor short/long disagreements
                # and rejected borderline examples early enough to affect later calls.
                utility = F(3.5 if disagree else 1.4 if public < 0 and available else .30)
                p = F(min(.9, F(remaining / horizon)*utility))
        self.active_rng = _next(self.active_rng)
        issued = None
        if self.active_rng / 4294967296. < p:
            issued = self._ticket(i,1,p,raw,short >= .5,long >= .5)
            self.active += 1
        self.public_labels.append(public)
        self.windows += 1
        return dict(window=i, raw=raw, public=public, activity_raw=activity, confidence=float(confidence),
                    activity_score=float(confidence), fall_score=float(fall_score), short_score=float(short),
                    long_score=float(long), quality=float(q), available=int(available), expert=int(expert),
                    shift=float(shift), aligned=int(aligned), updated=int(updated), disagreement=int(disagree),
                    generation=self.generation, queries=len(self.requests), ticket=issued["id"] if issued else 0,
                    query_probability=float(p))

    def reply(self, epoch, ticket, label):
        if epoch != self.epoch or not 1 <= ticket <= len(self.requests) or label not in (-1,0,1,2,3):
            return False
        r = self.requests[ticket-1]
        if r["answered"] or (r["kind"] == 1 and self.windows < r["window"]+DELAY):
            return False
        r["answered"], r["label"] = True, int(label)
        if r["kind"] == 2 or r["generation"] != self.generation:
            return True
        k = r["predicted"]
        self.last[k] = self.windows
        if k == label:
            self.correct[k] += 1
        else:
            self.wrong[k] += 1
        if r["short_fall"] != r["long_fall"]:
            if r["short_fall"] == (label==3):
                self.short_votes += 1
                self.long_votes = 0
            else:
                self.long_votes += 1
                self.short_votes = 0
            self.last_vote = self.windows
        return True

    def draw_audit(self):
        if self.windows != HORIZON or self.audit >= self.reserve:
            return None
        prior = {r["window"] for r in self.requests if r["kind"]==2}
        population = [i for i,p in enumerate(self.public_labels) if p >= 0 and i not in prior]
        n = len(population)
        if not n:
            return None
        # Decode one independent seed over ordered distinct indices. Successive
        # PRNG residues need not be uniform conditional on the first selection.
        if self.audit == 0:
            possibilities = n*(n-1) if self.reserve >= 2 and n >= 2 else n
            rank = (_next(self.audit_rng)-1) % possibilities
            self.audit_rng = rank//n + 1
            index = rank%n
        else:
            index = self.audit_rng-1
        i = population[index]
        self.audit += 1
        return self._ticket(i,2,F(1/n),self.public_labels[i])


def _audit_bound(n, k, errors, alpha=.05):
    if n == 0:
        return None
    den = math.comb(n,k)
    def cdf(total):
        return sum(math.comb(total,j)*math.comb(n-total,k-j) for j in range(errors+1)
                   if j <= total and 0 <= k-j <= n-total) / den
    return max(t for t in range(n+1) if cdf(t) >= alpha)


def run_session(model, x, y, cap=8, seed=1, align=True, fall_head=True, query="disagreement",
                delay=DELAY, epoch=1, respond=None, audit_seed=None):
    """Evaluator/broker. Pending replies arrive before the indicated next decision.

    respond(window, kind) may return False to simulate missing labels. Audits
    issue only after the final decision, and never enter a prospective gate.
    """
    x = _matrix(x)
    y = np.asarray(y)
    if len(x) != HORIZON or len(y) != HORIZON or delay < DELAY:
        raise ValueError("one 64-window epoch and a reply delay of at least three required")
    c = Controller(model, cap, seed, align, fall_head, query, epoch, audit_seed)
    z = model.normalized(x)
    q, available, expert = model.quality(x)
    base = model.logits(z,expert)
    rows, due = [], {}
    for i in range(HORIZON):
        if i in due:
            r = due[i]
            if respond is None or respond(r["window"], r["kind"]):
                c.reply(epoch,r["id"],int(y[r["window"]]))
        row = c._step(z[i],base[i],q[i],available[i],expert[i])
        rows.append(row)
        if row["ticket"]:
            due[i+delay] = c.requests[-1]
    while c.draw_audit() is not None:
        pass
    for r in c.requests:
        r["issue_window"] = HORIZON if r["kind"]==2 else r["window"]
        r["due_window"] = r["issue_window"] + delay
        if r["due_window"] >= HORIZON and (respond is None or respond(r["window"],r["kind"])):
            c.reply(epoch,r["id"],int(y[r["window"]]))
    audits = [r for r in c.requests if r["kind"]==2]
    accepted = sum(p >= 0 for p in c.public_labels)
    missing = sum(not r["answered"] for r in audits)
    errors = sum(r["answered"] and r["label"] != r["predicted"] for r in audits)
    audit_summary = dict(population=accepted, drawn=len(audits), answered=len(audits)-missing,
                         errors=errors, error_upper_count_95=_audit_bound(accepted,len(audits),errors+missing),
                         inclusion_probability=len(audits)/accepted if accepted else None)
    # K finite ranks have floor(M/K) or ceil(M/K) preimages, M=2^32-1.
    # Include an extra 1/M for receivers mapping a zero hardware seed to one.
    k = len(audits)
    assignments = math.perm(accepted,k) if k else 0
    delta = (assignments+1)/U32 if k else 0.
    audit_summary["uniform_design_tv_upper"] = delta
    audit_summary["ideal_error_upper_count_95"] = audit_summary["error_upper_count_95"]
    audit_summary["error_upper_count_95"] = _audit_bound(accepted,k,errors+missing,.05-delta)
    return rows, c.requests, [audit_summary]
