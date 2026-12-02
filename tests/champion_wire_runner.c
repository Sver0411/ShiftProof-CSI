/* Standalone archive trace runner. The frame format is typed little-endian on
 * the supported hosts. Each session has two PRNG seeds, 64 windows of 32
 * 128-byte wire slots, their uint64 masks, and 64 signed broker labels. */
#include <stdio.h>
#include "dsp.h"
#include "scoring.h"
#include "arithmetic.h"
#include "final_model.h"

static sp_window dsp;
static bf_session session;
static int8_t wire[64][32][128], labels[64];
static uint64_t mask[64][32];

static int emit(const bf_decision *d, const float *x, const uint8_t *leaves)
{
    uint32_t state[]={d->raw,d->public_label,d->activity_raw,d->available,d->expert,
        d->aligned,d->updated,d->disagreement,d->generation,d->queries,d->ticket.epoch,
        d->ticket.id,d->ticket.window,d->ticket.kind,sp_bits(d->ticket.probability),
        sp_bits(d->confidence),sp_bits(d->activity_score),sp_bits(d->fall_score),
        sp_bits(d->short_score),sp_bits(d->long_score),sp_bits(d->quality),sp_bits(d->shift),
        sp_bits(d->query_probability),session.active_rng,session.audit_rng,session.updates,
        session.streak,session.short_votes,session.long_votes,session.last_vote,
        (uint32_t)session.accepted,(uint32_t)(session.accepted>>32)};
    return fwrite(state,1,sizeof state,stdout)==sizeof state &&
           fwrite(x,sizeof *x,BF_FEATURES,stdout)==BF_FEATURES &&
           fwrite(leaves,1,112,stdout)==112 &&
           fwrite(session.mean,sizeof(float),BF_DIM,stdout)==BF_DIM &&
           fwrite(session.second,sizeof(float),BF_DIM,stdout)==BF_DIM;
}

static int run_session(uint32_t seed, uint32_t audit)
{
    unsigned due[BF_HORIZON]={0};
    sp_reset(&dsp);
    sp_legacy_init(&session,&bf_source_model,8,seed,audit,17);
    for (unsigned i=0;i<BF_HORIZON;++i) {
        if (due[i] && !sp_legacy_reply(&session,17,due[i],labels[i-BF_DELAY])) return 0;
        float feature[BF_FEATURES];
        for (unsigned t=0;t<BF_SLOTS;++t) {
            uint64_t valid=mask[i][t];
            int pushed=sp_push(&dsp,valid ? wire[i][t] : NULL,valid,feature);
            if (pushed!=(t==BF_SLOTS-1)) return 0;
        }
        bf_decision d;
        uint8_t leaves[112];
        if (!sp_legacy_step(&session,&bf_source_model,feature,&d,leaves) || !emit(&d,feature,leaves)) return 0;
        if (d.ticket.id && i+BF_DELAY<BF_HORIZON) due[i+BF_DELAY]=d.ticket.id;
    }
    bf_ticket t;
    unsigned audits=0;
    while (sp_legacy_audit(&session,&t)) {
        uint32_t words[]={t.epoch,t.id,t.window,t.kind,sp_bits(t.probability),(uint32_t)labels[t.window]};
        if (fwrite(words,1,sizeof words,stdout)!=sizeof words ||
            !sp_legacy_reply(&session,17,t.id,labels[t.window])) return 0;
        ++audits;
    }
    return fwrite(&audits,sizeof audits,1,stdout)==1;
}

int main(void)
{
    uint32_t seeds[2];
    size_t n;
    while ((n=fread(seeds,1,sizeof seeds,stdin))!=0) {
        if (n!=sizeof seeds || fread(wire,1,sizeof wire,stdin)!=sizeof wire ||
            fread(mask,1,sizeof mask,stdin)!=sizeof mask || fread(labels,1,sizeof labels,stdin)!=sizeof labels ||
            !run_session(seeds[0],seeds[1])) return 1;
    }
    return ferror(stdin) || fflush(stdout);
}
