#include "scoring.h"
#include "arithmetic.h"
#include <stddef.h>
#include <string.h>

static uint32_t advance(uint32_t s) {
    s ^= s << 13;
    s ^= s >> 17;
    return s ^ (s << 5);
}

static float clip(float x, float lo, float hi) {
    return sp_min(hi, sp_max(lo, x));
}

static void clear_evidence(bf_session *s) {
    memset(s->wrong, 0, sizeof(s->wrong));
    memset(s->correct, 0, sizeof(s->correct));
    memset(s->issued_generation, 0, sizeof(s->issued_generation));
    s->short_votes = s->long_votes = s->last_vote = 0;
}

int sp_legacy_init(bf_session *s, const bf_model *m, unsigned cap, uint32_t seed, uint32_t audit_seed, uint32_t epoch) {
    if (!s || !m || cap > BF_LIMIT || !epoch) return 0;
    for (int j = 0; j < BF_DIM; ++j)
        if (!(m->unit[j] > 0) || !(m->variance[j] > 0)) return 0;
    memset(s, 0, sizeof(*s));
    s->epoch = epoch;
    s->cap = cap;
    s->reserve = cap < 4 ? (cap ? 1u : 0u) : 2u;
    s->generation = 1;
    s->prev_quality = -1;
    s->align = s->fall_head = 1;
    s->query_mode = BF_DISAGREE;
    s->active_rng = seed ? seed : 1;
    s->audit_rng = audit_seed ? audit_seed : 1;
    for (int j = 0; j < BF_DIM; ++j) {
        s->mean[j] = m->anchor[j];
        s->second[j] = m->variance[j] + m->anchor[j]*m->anchor[j];
    }
    return 1;
}

void sp_logits(const bf_model *m, int expert, const float z[BF_DIM], float logits[BF_HEADS], uint8_t leaves[56]) {
    if (leaves) memset(leaves,255,56);
    for (int k = 0; k < BF_HEADS; ++k) {
        float sum = 0;
        for (int j = 0; j < BF_DIM; ++j) sum += m->weight[expert][k][0][j]*z[j];
        for (int j = 0; j < BF_DIM; ++j) sum += m->weight[expert][k][1][j]*sp_abs(z[j]);
        logits[k] = sum + m->bias[expert][k];
    }
    if (expert == 0 && m->has_trees) {
        int32_t accum[BF_HEADS] = {0};
        for (int t = 0; t < 56; ++t) {
            unsigned node = 0;
            for (int depth = 0; depth < 3; ++depth) {
                unsigned feature = m->tree_dims[t][node];
                int right = z[feature] > (float)m->tree_cuts[t][node]/128.f;
                node = 2*node + 1 + (unsigned)right;
            }
            if (leaves) leaves[t] = (uint8_t)(node-7);
            for (int k = 0; k < BF_HEADS; ++k)
                accum[k] += m->tree_leaves[t][node-7][k];
        }
        for (int k = 0; k < BF_HEADS; ++k)
            logits[k] = .2f*logits[k] + .8f*((float)accum[k]/256.f);
    }
}

static float penalty(const bf_session *s, unsigned k) {
    unsigned credit = s->correct[k]/2;
    return .045f * (s->wrong[k] <= credit ? 0 :
                    s->wrong[k] - credit > 3 ? 3 : s->wrong[k]-credit);
}

static void issue(bf_session *s, unsigned i, unsigned kind, float probability,
                  int pred, int short_fall, int long_fall, bf_ticket *ticket) {
    bf_request *r = &s->requests[s->spent++];
    *r = (bf_request){.window=i, .kind=kind, .generation=s->generation,
                      .predicted=pred, .short_fall=short_fall, .long_fall=long_fall,
                      .probability=probability};
    *ticket = (bf_ticket){s->epoch, s->spent, i, kind, probability};
}

void sp_observe(const bf_model *m, const float x[BF_DIM], sp_scores *s)
{
    float floor = sp_min(x[4],sp_min(x[5],x[6]));
    float qc[] = {1, sp_log1p(1.e5f*sp_max(0,floor)), sp_log1p(8*sp_max(0,x[44])),
                  1-x[45], 1-x[46], x[47]};
    s->quality = 0;
    for (unsigned j=0; j<6; ++j) s->quality+=m->quality_weight[j]*qc[j];
    s->available=x[45]>=.4f && x[46]>=.22f && x[47]<=.55f && s->quality<=m->unavailable_cut;
    s->expert=s->quality>m->quality_cut && m->noise;
    float squared = 0;
    for (int j=0; j<BF_DIM; ++j) {
        s->z[j]=clip((sp_asinh(sp_div(x[j],m->unit[j]))-m->mean[j])*m->scale[j],-6,6);
        squared+=s->z[j]*s->z[j];
    }
    s->shift=sp_sqrt(sp_div(squared,BF_DIM));
    sp_logits(m,s->expert,s->z,s->logits,s->leaves);
}

int sp_best(const float logits[BF_HEADS], int classes)
{
    int best=0;
    for (int k=1; k<classes; ++k) if (logits[k]>logits[best]) best=k;
    return best;
}

int sp_legacy_step(bf_session *s, const bf_model *m, const float x[BF_DIM], bf_decision *out, uint8_t leaves[112]) {
    if (!s || !s->epoch || !m || !x || !out || s->windows >= BF_HORIZON) return 0;
    for (int j=0; j<BF_DIM; ++j) if (!sp_finite(x[j])) return 0;
    bf_decision d = {0};
    sp_scores base;
    sp_observe(m,x,&base);
    float *z=base.z, *logits=base.logits;
    if (leaves) {
        memcpy(leaves,base.leaves,56);
        memset(leaves+56,255,56);
    }
    unsigned i=s->windows;
    d.quality=base.quality;
    d.available=base.available;
    d.expert=base.expert;
    d.shift=base.shift;
    int band=d.available ? d.quality>m->quality_cut : 2;
    s->streak = d.shift > m->shift_cut ? s->streak+1 : 0;
    if ((s->prev_quality >= 0 && band != s->prev_quality) || s->streak == 3) {
        ++s->generation;
        clear_evidence(s);
    }
    s->prev_quality = band;
    d.generation = s->generation;
    for (int k = 0; k < 4; ++k)
        if (i - s->issued_generation[k] >= 12) s->wrong[k] = s->correct[k] = 0;
    if (i-s->last_vote >= 12) s->short_votes = s->long_votes = 0;
    float w = s->short_votes >= 2 ? .85f : s->long_votes >= 2 ? .45f : .65f;
    float unaligned = w*logits[4] + (1-w)*logits[5];

    d.aligned = s->align && !band && s->updates >= 4;
    if (d.aligned) {
        float a[BF_DIM];
        for (int j = 0; j < BF_DIM; ++j) {
            float var = sp_max(.04f,s->second[j]-s->mean[j]*s->mean[j]);
            float ratio = clip(sp_sqrt(sp_div(var,m->variance[j])), .75f, 1.5f);
            float offset = .5f*clip(s->mean[j]-m->anchor[j],-1.3f,1.3f);
            a[j] = m->anchor[j] + sp_div(z[j]-m->anchor[j]-offset,.5f+.5f*ratio);
        }
        sp_logits(m,d.expert,a,logits,leaves ? leaves+56 : NULL);
    }
    int nonfall = 0, second = -1;
    for (int k = 1; k < 3; ++k) if (logits[k] > logits[nonfall]) nonfall = k;
    d.activity_raw = logits[3] > logits[nonfall] ? 3 : nonfall;
    for (int k = 0; k < 4; ++k)
        if (k != d.activity_raw && (second < 0 || logits[k] > logits[second])) second = k;
    d.confidence = d.activity_score = logits[d.activity_raw]-logits[second];
    d.short_score = logits[4];
    d.long_score = logits[5];
    float binary = sp_max(unaligned, w*logits[4]+(1-w)*logits[5]);
    d.fall_score = s->fall_head ? binary : logits[3]-logits[nonfall];
    d.raw = s->fall_head ? (binary >= .5f ? 3 : nonfall) : d.activity_raw;
    float cut = s->fall_head ? m->fall_cut : m->class_fall_cut;
    if (!d.available) d.public_label = BF_UNAVAILABLE;
    else if (d.fall_score >= cut+penalty(s,3)) d.public_label = 3;
    else if (d.activity_raw != 3 && d.confidence >= m->activity_cut[d.activity_raw]+penalty(s,(unsigned)d.activity_raw))
        d.public_label = d.activity_raw;
    else d.public_label = BF_WITHHOLD;
    d.disagreement = (logits[4] >= .5f) != (logits[5] >= .5f);
    d.updated = s->align && !band && binary < .45f && d.raw != 3 && d.activity_raw != 3;
    if (d.updated) {
        for (int j = 0; j < BF_DIM; ++j) {
            s->mean[j] += .0625f*(z[j]-s->mean[j]);
            s->second[j] += .0625f*(z[j]*z[j]-s->second[j]);
        }
        ++s->updates;
    }
    unsigned remaining = s->cap-s->reserve-s->active;
    int horizon = BF_HORIZON-BF_DELAY-(int)i;
    if (s->query_mode && remaining && horizon > 0) {
        if (s->query_mode == BF_TIMED)
            d.query_probability = (i*(s->cap-s->reserve)/(BF_HORIZON-BF_DELAY) >= s->active);
        else {
            float p = sp_div(remaining,horizon);
            float utility = d.disagreement ? 3.5f : d.public_label < 0 && d.available ? 1.4f : .30f;
            d.query_probability = s->query_mode == BF_UNIFORM ? sp_min(1,p) : sp_min(.9f,p*utility);
        }
    }
    s->active_rng = advance(s->active_rng);
    uint64_t scaled = (uint64_t)(d.query_probability * 0x1p32f);
    /* Odds are exact binary32 dyadics on this policy grid. */
    if (s->active_rng < scaled) {
        issue(s,i,BF_ACTIVE,d.query_probability,d.raw,logits[4]>=.5f,logits[5]>=.5f,&d.ticket);
        ++s->active;
    }
    s->public_labels[i] = (int8_t)d.public_label;
    if (d.public_label >= 0) s->accepted |= UINT64_C(1)<<i;
    ++s->windows;
    d.queries = s->spent;
    *out = d;
    return 1;
}

int sp_legacy_reply(bf_session *s, uint32_t epoch, unsigned id, int label) {
    if (!s || s->epoch != epoch || !id || id > s->spent || label < -1 || label > 3) return 0;
    bf_request *r = &s->requests[id-1];
    if (r->answered || (r->kind == BF_ACTIVE && s->windows < r->window+BF_DELAY)) return 0;
    r->label = label;
    r->answered = 1;
    if (r->kind == BF_AUDIT || r->generation != s->generation) return 1;
    int k = r->predicted;
    s->issued_generation[k] = s->windows;
    if (k == label) ++s->correct[k];
    else ++s->wrong[k];
    if (r->short_fall != r->long_fall) {
        if (r->short_fall == (label == 3)) {
            ++s->short_votes;
            s->long_votes = 0;
        } else {
            ++s->long_votes;
            s->short_votes = 0;
        }
        s->last_vote = s->windows;
    }
    return 1;
}

int sp_legacy_audit(bf_session *s, bf_ticket *out) {
    if (!s || !out || s->windows != BF_HORIZON || !s->query_mode || s->audit >= s->reserve) return 0;
    if (!s->audit) s->audit_remaining = s->accepted;
    unsigned n = 0;
    for (uint64_t mask = s->audit_remaining; mask; mask &= mask-1) ++n;
    if (!n) return 0;
    unsigned rank;
    if (!s->audit) {
        unsigned all = s->reserve >= 2 && n >= 2 ? n*(n-1) : n;
        unsigned pair = (advance(s->audit_rng)-1)%all;
        rank = pair%n;
        s->audit_rng = pair/n + 1;
    } else {
        rank = s->audit_rng-1;
    }
    for (unsigned i = 0; i < BF_HORIZON; ++i) {
        uint64_t bit = UINT64_C(1)<<i;
        if (!(s->audit_remaining & bit)) continue;
        if (rank) { --rank; continue; }
        issue(s,i,BF_AUDIT,sp_div(1,n),s->public_labels[i],0,0,out);
        s->audit_remaining ^= bit;
        ++s->audit;
        return 1;
    }
    return 0;
}
