"""Source-fit controls and causal adapters for the earlier A–D deployment schedules."""
import numpy as np

from experiments.baselines import Baseline, SelfTrainer
from experiments.controller import FrozenModel
from experiments.incumbents import robust_d as D, transport_c as C
from experiments.incumbents.track_a import adapter as A
from scripts.rf_reference import features as b_features
from experiments.showdown_rooms import CAPS, DELAY

SUPERVISED = ("raw_amplitude", "unwrapped_phase", "pca_linear", "spectrogram_mlp")


def cutpoints(confidence):
    ordered = np.sort(confidence)[::-1]
    return [float(ordered[(len(ordered)*k + 9)//10 - 1]) for k in range(1, 10)] + [-np.inf]


def extract(fn, windows):
    return np.concatenate([fn(windows[i:i+64]) for i in range(0, len(windows), 64)])


class Controls:
    def __init__(self, h, x, y, hc, xc, yc, model, noisy):
        known, calibrated = y >= 0, yc >= 0
        self.x, self.y = x[known], y[known]
        self.supervised = {m: Baseline(m, h[known], self.y, 9107) for m in SUPERVISED}
        # Augmented competitors receive the same clean/contaminated source pairs
        # used by the final expert. Labels for unmodelled activities are excluded.
        hn, _, yn = noisy
        pooled = np.concatenate((h[known], hn[yn >= 0]))
        py = np.r_[self.y, yn[yn >= 0]]
        for m in SUPERVISED:
            self.supervised['augmented_'+m] = Baseline(m, pooled, py, 9107)
        del pooled
        a, ac = extract(A.native_features, h[known]), extract(A.native_features, hc[calibrated])
        b, bc = extract(b_features, h[known]), extract(b_features, hc[calibrated])
        self.am = A.fit_model(a, self.y, ac, yc[calibrated])
        self.b = b
        self.bm = FrozenModel(b, self.y)
        self.bq = self.bm.calibrate(bc, yc[calibrated])
        self.cm = C.fit_source(b, self.y, bc, yc[calibrated])
        self.dm = D.fit(extract(D.features, h[known]), self.y, extract(D.features, hc[calibrated][:80]), yc[calibrated][:80])
        self.model = model
        self.cuts = {m: cutpoints(clf.predict(hc)[1]) for m, clf in self.supervised.items()}
        score = model.score(xc)
        final_st=[]; c_st=[]
        for i in range(0,len(xc),64):
            final_st.extend(SelfTrainer(self.x,self.y).predict(xc[i:i+64])[1])
            mask=calibrated[i:i+64]
            c_st.extend(SelfTrainer(b,self.y).predict(extract(b_features,hc[i:i+64][mask]))[1])
        self.cuts.update(final_frozen=cutpoints(score['confidence']),
                         final_selftrain=cutpoints(final_st),
                         c_frozen=cutpoints(self.cm.score(bc)[1]),
                         c_selftrain=cutpoints(c_st),
                         b_frozen=cutpoints(self.bm.score(extract(b_features, hc))[1]))
        self.fallcuts = cutpoints(score['fall_score'])
        self.activitycuts = cutpoints(score['activity_score'])

    def run(self, h, x, y):
        """Only explicit charged feedback paths read a target label in this adapter."""
        n = len(y)
        points = {}
        def add(name, raw, public, requests=()):
            points[name] = (np.asarray(raw, int), np.asarray(public, int), list(requests))
        def cuts(name, raw, conf):
            for k, cut in enumerate(self.cuts[name], 1):
                add(f'{name}/cut{k}', raw, np.where(conf >= cut, raw, -1))
        for name, clf in self.supervised.items():
            cuts(name, *clf.predict(h))
        raw, conf, _ = SelfTrainer(self.x, self.y).predict(x)
        cuts('final_selftrain', raw, conf)
        score = self.model.score(x)
        cuts('final_frozen', score['raw'], score['confidence'])
        a, b, d = A.native_features(h), b_features(h), D.features(h)
        cuts('c_frozen', *self.cm.score(b))
        cuts('c_selftrain', *SelfTrainer(self.b,self.y).predict(b)[:2])
        cuts('b_frozen', *self.bm.score(b)[:2])
        # Selective binary head paired with the frozen activity rule, including a
        # fall-only option. Every scalar cut was set using held source rooms.
        for j, fcut in enumerate(self.fallcuts):
            fall = (score['fall_score'] >= fcut) & score['available']
            for k in (1, 4, 7, 10):
                keep = (score['activity_score'] >= self.activitycuts[k-1]) & (score['activity_raw'] != 3)
                public = np.where(fall, 3, np.where(keep & score['available'], score['activity_raw'], -1))
                add(f'final_dual/f{j+1}_a{k}', score['raw'], public)
            add(f'fall_only/cut{j+1}', score['raw'], np.where(fall, 3, -1))
        vacant = np.full(n, -1)
        add('abstain', vacant, vacant)
        # Old block policies spend their setup time on this same wall clock.
        # All 24 requests are issued at their own clip deadline. Freeze outputs
        # until the last reply arrives three windows after the last issue.
        pilot = 5
        tickets = list(range(pilot, pilot + 24))
        start = tickets[-1] + DELAY
        for target in (False, True):
            am = A.Model.from_buffer_copy(self.am)
            trigger = np.count_nonzero(A.native_predict(a[:pilot], am)['decision'] == -2) >= 3
            aq = tickets if target and trigger else []
            first = start if aq else pilot
            if aq:
                A.native_recalibrate(am, a[aq], y[aq], len(aq))
            ar = A.native_predict(a[first:], am, adapt_rate=.025)
            aforced = A.native_predict(a[:first], A.Model.from_buffer_copy(self.am))['raw']
            add('A/block' if target else 'A/source', np.r_[aforced, ar['raw']],
                np.r_[vacant[:first], ar['decision']], aq)
            trigger = np.sum(self.bm.score(b[:pilot])[2] > self.bq[1]) >= 3
            bq = tickets if target and trigger else []
            first = start if bq else pilot
            lock = bool(bq and np.any(y[bq] < 0))
            thresholds = self.bm.calibrate(b[bq], y[bq]) if bq and not lock else self.bq
            br, _, bp, _, _ = self.bm.predict(b, *thresholds, lock=lock)
            bp[:first] = -1
            add('B/block' if target else 'B/source', br, bp, bq)
            dq = tickets if target else []
            first = start if dq else pilot
            dm = D.recalibrate(self.dm, d[dq], y[dq], 10) if dq else self.dm
            dr, _, _, elig = D._rule(dm, d)
            dp = np.where(elig & dm.certified, dr, -1)
            dp[:first] = -1
            add('D/block' if target else 'D/source', dr, dp, dq)
        for cap in CAPS:
            for policy in ('active', 'uniform', 'frozen_gate'):
                gate = C.Session(self.cm, budget=cap, adapt=policy!='frozen_gate',
                                 policy='active' if policy=='frozen_gate' else policy, horizon=n)
                forced, public, issued = [], [], []
                for t, f in enumerate(b):
                    if t-DELAY in issued:
                        gate.feedback(t-DELAY, int(y[t-DELAY]))
                    row = gate.step(t, f)
                    forced.append(row['raw'])
                    public.append(row['decision'])
                    if row['query']:
                        issued.append(t)
                add(f'C/{policy}{cap}', forced, public, issued)
        return points
