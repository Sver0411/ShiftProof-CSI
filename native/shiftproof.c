#include "shiftproof.h"

#include <math.h>
#include <string.h>

/* 2 cos(2 pi m / 32), for m = 1,2,3,5,8,11,14. */
static const double coef[SP_BINS] = {
    1.9615705608064609, 1.8477590650225735, 1.6629392246050905,
    1.1111404660392046, 0.0, -1.1111404660392046, -1.8477590650225735
};

void sp_window_reset(sp_window *w)
{
    if (w) *w = (sp_window){0};
}

static void quotient_half(const sp_complex *f, int start, double *re, double *im)
{
    double sr = 0.0, si = 0.0;
    unsigned used = 0;
    for (int i = start; i < start + 10; ++i) {
        sp_complex l = f[i - 8], mid = f[i], r = f[i + 8];
        if ((l.re == 0 && l.im == 0) || (mid.re == 0 && mid.im == 0) ||
            (r.re == 0 && r.im == 0)) continue;
        /* A common amplitude rescaling prevents large/small CSI from
         * overflowing/underflowing both quartic terms together. */
        double scale = fmax(fmax(fabs(l.re), fabs(l.im)), fmax(fabs(r.re), fabs(r.im)));
        scale = fmax(scale, fmax(fabs(mid.re), fabs(mid.im)));
        l.re /= scale; l.im /= scale; r.re /= scale; r.im /= scale;
        mid.re /= scale; mid.im /= scale;
        double ar = l.re * r.re - l.im * r.im;
        double ai = l.re * r.im + l.im * r.re;
        double br = mid.re * mid.re - mid.im * mid.im;
        double bi = 2.0 * mid.re * mid.im;
        double den = ar * ar + ai * ai + br * br + bi * bi;
        if (den == 0.0) continue;
        sr += 2.0 * (ar * br + ai * bi) / den;
        si += 2.0 * (ai * br - ar * bi) / den;
        ++used;
    }
    if (used) { *re = sr / used; *im = si / used; }
}

static void amplitude_tilt(const sp_complex *half, double *out)
{
    double scale = 0.0;
    for (int i = 0; i < 26; ++i)
        scale = fmax(scale, fmax(fabs(half[i].re), fabs(half[i].im)));
    if (scale == 0.0) return;
    double energy[2] = {0};
    for (int i = 0; i < 26; ++i) {
        double re = half[i].re / scale, im = half[i].im / scale;
        energy[i / 13] += re * re + im * im;
    }
    *out = (energy[1] - energy[0]) / (energy[1] + energy[0]);
}

int sp_push(sp_window *w, const sp_complex frame[SP_TONES], double out[SP_FEATURES])
{
    if (!w || !frame || !out || w->count >= SP_WINDOW) return -1;
    for (int i = 0; i < SP_TONES; ++i)
        if (!isfinite(frame[i].re) || !isfinite(frame[i].im)) return -1;
    double x[SP_CHANNELS];
    memcpy(x, w->previous, sizeof(x));
    quotient_half(frame, 8, x, x + 1);
    quotient_half(frame, 34, x + 2, x + 3);
    amplitude_tilt(frame, x + 4);
    amplitude_tilt(frame + 26, x + 5);
    double diff[2] = {0};
    for (int ch = 0; ch < SP_CHANNELS; ++ch) {
        double d = x[ch] - w->previous[ch];
        diff[ch >= 4] += d * d;
        w->previous[ch] = x[ch];
        for (int m = 0; m < SP_BINS; ++m) {
            double next = x[ch] + coef[m] * w->s1[ch][m] - w->s2[ch][m];
            w->s2[ch][m] = w->s1[ch][m];
            w->s1[ch][m] = next;
        }
    }
    if (w->count) {
        for (int g = 0; g < 2; ++g) {
            w->diff_sum[g] += diff[g];
            w->diff_max[g] = fmax(w->diff_max[g], diff[g]);
        }
    }
    if (++w->count < SP_WINDOW) return 0;
    for (int g = 0; g < 2; ++g) {
        double *block = out + 10 * g;
        int first = g ? 4 : 0, end = g ? 6 : 4;
        for (int m = 0; m < SP_BINS; ++m) {
            double power = 0.0;
            for (int ch = first; ch < end; ++ch) {
                double a = w->s1[ch][m], b = w->s2[ch][m];
                power += fmax(0.0, a*a + b*b - coef[m]*a*b);
            }
            block[m] = power / (SP_WINDOW * SP_WINDOW);
        }
        block[7] = w->diff_sum[g] / (SP_WINDOW - 1);
        block[8] = w->diff_max[g];
        block[9] = w->diff_sum[g] > 1e-24 ? w->diff_max[g] / w->diff_sum[g] : 0.0;
    }
    sp_window_reset(w);
    return 1;
}

int sp_session_init(sp_session *s, const sp_model *model)
{
    if (!s || !model || isnan(model->qclass) || isnan(model->qshift) ||
        model->qclass == -INFINITY || model->qshift < 0.0) return 0;
    for (int j = 0; j < SP_FEATURES; ++j) {
        if (!isfinite(model->mean[j]) || !isfinite(model->scale[j]) ||
            model->scale[j] <= 0.0) return 0;
        for (int c = 0; c < SP_CLASSES; ++c)
            if (!isfinite(model->centroids[c][j])) return 0;
    }
    *s = (sp_session){.qclass = model->qclass, .qshift = model->qshift, .stage = SP_PILOTING};
    return 1;
}

int sp_score(const sp_model *model, const double x[SP_FEATURES], sp_scores *out)
{
    if (!model || !x || !out) return 0;
    double d[SP_CLASSES] = {0};
    for (int j = 0; j < SP_FEATURES; ++j) {
        double z = (x[j] - model->mean[j]) / model->scale[j];
        for (int c = 0; c < SP_CLASSES; ++c) {
            double diff = z - model->centroids[c][j];
            d[c] += diff * diff;
        }
    }
    for (int c = 0; c < SP_CLASSES; ++c)
        if (!isfinite(d[c])) return 0;
    out->shift = INFINITY;
    for (int c = 0; c < SP_CLASSES; ++c) {
        double alternative = INFINITY;
        for (int k = 0; k < SP_CLASSES; ++k)
            if (k != c) alternative = fmin(alternative, d[k]);
        out->class_score[c] = d[c] - alternative;
        out->shift = fmin(out->shift, d[c]);
    }
    return 1;
}

sp_label sp_predict(const sp_scores *sc, double qclass, double qshift, unsigned *set_mask)
{
    if (!sc || isnan(qclass) || isnan(qshift) || !isfinite(sc->shift)) return SP_INVALID;
    unsigned mask = 0, hits = 0;
    sp_label label = SP_ABSTAIN;
    for (int c = 0; c < SP_CLASSES; ++c) {
        if (!isfinite(sc->class_score[c])) return SP_INVALID;
        if (sc->class_score[c] <= qclass) {
            mask |= 1u << c;
            ++hits;
            label = (sp_label)c;
        }
    }
    if (set_mask) *set_mask = mask;
    if (sc->shift > qshift) return SP_SHIFT;
    return hits == 1 ? label : SP_ABSTAIN;
}

/* Fixed n=24 permits insertion sort without a libc comparator or heap. */
static double order_stat(double *v, unsigned rank)
{
    for (unsigned i = 1; i < SP_BUDGET; ++i) {
        double x = v[i];
        unsigned j = i;
        while (j && v[j-1] > x) { v[j] = v[j-1]; --j; }
        v[j] = x;
    }
    return v[rank - 1];
}

sp_label sp_observe(sp_session *s, const sp_model *model, const double x[SP_FEATURES],
                    int audited_label, unsigned *set_mask)
{
    if (!s || !model || !x) return SP_INVALID;
    if (set_mask) *set_mask = 0;
    sp_scores sc;
    if (!sp_score(model, x, &sc)) return SP_INVALID;
    if (s->stage == SP_LOCKED) {
        if (set_mask) (void)sp_predict(&sc, s->qclass, s->qshift, set_mask);
        return SP_SHIFT;
    }
    if (s->stage == SP_PILOTING) {
        s->pilot_alarms += sc.shift > s->qshift;
        if (++s->pilot_seen == SP_PILOT)
            s->stage = s->pilot_alarms >= 3 ? SP_AUDITING : SP_READY;
        return SP_PENDING;
    }
    if (s->stage == SP_AUDITING) {
        if (s->labels_used >= SP_BUDGET ||
            (audited_label != SP_UNKNOWN && (audited_label < 0 || audited_label >= SP_CLASSES)))
            return SP_INVALID;
        unsigned i = s->labels_used++;
        if (audited_label == SP_UNKNOWN) s->unknown_seen = 1;
        else s->label_scores[i] = sc.class_score[audited_label];
        s->shift_scores[i] = sc.shift;
        if (s->labels_used == SP_BUDGET) {
            if (s->unknown_seen) { s->stage = SP_LOCKED; return SP_PENDING; }
            /* ceil((24+1) * .90) = 23; ceil((24+1) * .95) = 24 */
            s->qclass = order_stat(s->label_scores, 23);
            s->qshift = order_stat(s->shift_scores, 24);
            s->stage = SP_READY;
        }
        return SP_PENDING;
    }
    if (s->stage != SP_READY) return SP_INVALID;
    return sp_predict(&sc, s->qclass, s->qshift, set_mask);
}
