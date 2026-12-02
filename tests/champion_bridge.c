#include <stddef.h>
#include "dsp.h"
#include "policy.h"
#include "arithmetic.h"
#include SP_MODEL_HEADER

static sp_window window;
#ifndef SP_CHART_ONLY
static bf_session legacy;
static sp_policy policy;

size_t sp_policy_bytes(void) { return sizeof policy; }
size_t sp_legacy_bytes(void) { return sizeof legacy; }
#endif

void sp_host_features(const int8_t *wire, const uint64_t *masks, unsigned n, float *out)
{
    sp_reset(&window);
    for (unsigned i=0;i<n*BF_SLOTS;++i)
        sp_push(&window, masks[i] ? wire+i*128 : NULL, masks[i], out+(i/BF_SLOTS)*BF_FEATURES);
}

void sp_host_chart(const float *x, unsigned n, float *out)
{
    for (unsigned i=0;i<n;++i) {
        sp_scores s;
        sp_observe(&bf_source_model,x+i*BF_DIM,&s);
        float *row=out+i*(BF_DIM+BF_HEADS+4);
        memcpy(row,s.z,sizeof s.z);
        memcpy(row+BF_DIM,s.logits,sizeof s.logits);
        row[BF_DIM+BF_HEADS]=s.quality;
        row[BF_DIM+BF_HEADS+1]=(float)s.available;
        row[BF_DIM+BF_HEADS+2]=(float)s.expert;
        row[BF_DIM+BF_HEADS+3]=s.shift;
    }
}

#ifndef SP_CHART_ONLY
int sp_host_init(int historical, unsigned cap, uint32_t rng, uint32_t audit)
{
    return historical ? sp_legacy_init(&legacy,&bf_source_model,cap,rng,audit,17) :
                        sp_policy_init(&policy,cap,rng,audit,17);
}
int sp_host_step(int historical, const float *x, sp_result *row, uint8_t leaves[112])
{
    memset(row,0,sizeof *row);
    if (historical) return sp_legacy_step(&legacy,&bf_source_model,x,&row->decision,leaves);
    return sp_step(&policy,&bf_source_model,&sp_source_calibration,x,row);
}
int sp_host_reply(int historical, unsigned id, int label, int adjudicated, unsigned now, int prior)
{
    if (historical) return sp_legacy_reply(&legacy,17,id,label);
    return sp_reply(&policy,id,label,adjudicated,now,prior);
}
int sp_host_audit(int historical, bf_ticket *t)
{
    return historical ? sp_legacy_audit(&legacy,t) : sp_audit(&policy,t);
}

void sp_host_state(int historical, uint32_t *words)
{
    if (historical) {
        for (unsigned j=0;j<BF_DIM;++j) {
            *words++=sp_bits(legacy.mean[j]);
            *words++=sp_bits(legacy.second[j]);
        }
        const unsigned state[]={legacy.active_rng,legacy.audit_rng,legacy.windows,legacy.cap,
            legacy.reserve,legacy.spent,legacy.active,legacy.audit,legacy.generation,legacy.updates,
            legacy.streak,legacy.short_votes,legacy.long_votes,legacy.last_vote,(uint32_t)legacy.prev_quality,
            (uint32_t)legacy.accepted,(uint32_t)(legacy.accepted>>32),
            (uint32_t)legacy.audit_remaining,(uint32_t)(legacy.audit_remaining>>32)};
        memcpy(words,state,sizeof state);
        words+=sizeof state/sizeof state[0];
        for (unsigned i=0;i<4;++i) {
            *words++=legacy.issued_generation[i];
            *words++=legacy.wrong[i];
            *words++=legacy.correct[i];
        }
        for (unsigned i=0;i<BF_HORIZON;++i) *words++=(uint32_t)legacy.public_labels[i];
        for (unsigned i=0;i<BF_LIMIT;++i) {
            const bf_request *r=&legacy.requests[i];
            *words++=r->window; *words++=r->kind; *words++=r->generation;
            *words++=(uint32_t)r->predicted; *words++=(uint32_t)r->short_fall;
            *words++=(uint32_t)r->long_fall; *words++=(uint32_t)r->answered;
            *words++=(uint32_t)r->label; *words++=sp_bits(r->probability);
        }
    } else {
        const unsigned state[]={policy.active_rng,policy.audit_rng,policy.windows,policy.cap,
            policy.reserve,policy.spent,policy.active,policy.audit,policy.generation,policy.band,
            policy.shape_run,sp_bits(policy.clutter),(uint32_t)policy.accepted,
            (uint32_t)(policy.accepted>>32),(uint32_t)policy.audit_remaining,
            (uint32_t)(policy.audit_remaining>>32)};
        memcpy(words,state,sizeof state);
        words+=sizeof state/sizeof state[0];
        for (unsigned i=0;i<SP_CELLS;++i) {
            *words++=policy.last_seen[i]; *words++=policy.pending[i];
        }
        for (unsigned i=0;i<BF_HORIZON;++i) *words++=(uint32_t)policy.labels[i];
        for (unsigned i=0;i<BF_LIMIT;++i) {
            const sp_request *r=&policy.requests[i];
            *words++=r->window; *words++=r->generation; *words++=r->flags;
            *words++=r->cell; *words++=(uint32_t)r->label;
        }
    }
}
#endif
