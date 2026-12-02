#include "policy.h"
#include "arithmetic.h"

enum { REQUEST_AUDIT=1, REQUEST_ANSWERED=2, REQUEST_CONTRADICTION=4 };

static uint32_t next(uint32_t x)
{
    x ^= x << 13;
    x ^= x >> 17;
    return x ^ (x << 5);
}

int sp_policy_init(sp_policy *p, unsigned cap, uint32_t rng, uint32_t audit, uint32_t epoch)
{
    if (!p || cap > BF_LIMIT || !epoch) return 0;
    memset(p,0,sizeof *p);
    p->epoch=epoch;
    p->cap=(uint8_t)cap;
    p->reserve=(uint8_t)(cap>=4 ? 2 : cap ? 1 : 0);
    p->active_rng=rng ? rng : 1;
    p->audit_rng=audit ? audit : 1;
    p->generation=1;
    p->band=255;
    memset(p->last_seen,255,sizeof p->last_seen);
    return 1;
}

static void issue(sp_policy *p, unsigned i, unsigned cell, int audit,
                  float probability, bf_ticket *ticket)
{
    sp_request *r=&p->requests[p->spent++];
    *r=(sp_request){(uint8_t)i,p->generation,audit ? REQUEST_AUDIT : 0,(uint8_t)cell,-1};
    *ticket=(bf_ticket){p->epoch,p->spent,i,audit ? BF_AUDIT : BF_ACTIVE,probability};
}

static float shape_residual(const sp_calibration *c, const float z[BF_DIM])
{
    float residual[4], dot[2]={0}, sum=0;
    for (int j=0;j<4;++j) {
        residual[j]=(z[34+j]-c->shape_anchor[j])*c->shape_scale[j];
        for (int k=0;k<2;++k) dot[k]+=residual[j]*c->shape_basis[k][j];
    }
    for (int j=0;j<4;++j) {
        float r=residual[j]-dot[0]*c->shape_basis[0][j]-dot[1]*c->shape_basis[1][j];
        sum+=r*r;
    }
    return sum*.25f;
}

static unsigned contradictions(const sp_policy *p, unsigned cell, unsigned now)
{
    unsigned n=0;
    for (unsigned j=0;j<p->spent;++j) {
        const sp_request *r=&p->requests[j];
        n+=(r->flags & REQUEST_CONTRADICTION) && r->cell==cell &&
            r->generation==p->generation && now-r->window<SP_TTL;
    }
    return n;
}

int sp_step(sp_policy *p, const bf_model *m, const sp_calibration *c,
            const float x[BF_DIM], sp_result *out)
{
    if (!p || !m || !c || !x || !out || !p->epoch || p->windows>=BF_HORIZON) return 0;
    for (int j=0;j<BF_DIM;++j) if (!sp_finite(x[j])) return 0;
    sp_result row={0};
    bf_decision *d=&row.decision;
    sp_scores s;
    sp_observe(m,x,&s);
    unsigned i=p->windows;
    row.shape=shape_residual(c,s.z);
    int weak=x[22]<c->weak_floor && x[42]<c->weak_floor;
    unsigned band=!s.available || weak ? 2u : (unsigned)s.expert;
    p->shape_run=band==0 && row.shape>c->shape_cut ? p->shape_run+1 : 0;
    if ((p->band!=255 && band!=p->band) || p->shape_run==3) {
        ++p->generation;
        memset(p->last_seen,255,sizeof p->last_seen);
        memset(p->pending,0,sizeof p->pending);
        p->clutter=0;
    }
    p->band=(uint8_t)band;
    row.reasons=(uint8_t)((!s.available ? SP_ERASURE : 0) | (weak ? SP_WEAK : 0) |
                         (p->shape_run>=3 ? SP_SHAPE : 0) | (s.expert ? SP_NOISE : 0));
    row.clutter=p->clutter;
    d->quality=s.quality;
    d->shift=s.shift;
    d->expert=s.expert;
    d->available=band!=2;
    d->generation=p->generation;
    d->activity_raw=sp_best(s.logits,4);
    int routine=sp_best(s.logits,3), second=-1;
    for (int k=0;k<4;++k)
        if (k!=d->activity_raw && (second<0 || s.logits[k]>s.logits[second])) second=k;
    d->confidence=d->activity_score=s.logits[d->activity_raw]-s.logits[second];
    d->short_score=s.logits[4];
    d->long_score=s.logits[5];
    d->fall_score=.65f*s.logits[4]+.35f*s.logits[5];
    d->raw=d->fall_score>=.5f ? 3 : routine;
    d->disagreement=(s.logits[4]>=.5f)!=(s.logits[5]>=.5f);

    const float *beta=c->correctness[routine];
    row.routine_score=beta[0]+beta[1]*d->confidence+beta[2]*s.quality+beta[3]*d->fall_score;
    int proposed=d->fall_score>=c->fall ? 3 : routine;
    float distance=proposed==3 ? d->fall_score-c->fall : row.routine_score-c->routine[routine];
    unsigned cell=(unsigned)proposed*2+(unsigned)s.expert;
    int suppressed=contradictions(p,cell,i)>=2;
    if (suppressed) row.reasons|=SP_QUARANTINE;
    d->public_label=!d->available ? BF_UNAVAILABLE : BF_WITHHOLD;
    if (d->available && !suppressed &&
        (proposed==3 || (d->activity_raw==routine && distance>=0)))
        d->public_label=proposed;

    p->active_rng=next(p->active_rng);
    row.uniform=p->active_rng;
    row.proposed=(uint8_t)proposed;
    row.cell=(uint8_t)cell;
    row.gate_distance=distance;
    int recent=p->last_seen[cell]<i && i-p->last_seen[cell]<=6;
    unsigned pending=p->pending[cell];
    int outstanding=pending && !(p->requests[pending-1].flags & REQUEST_ANSWERED) &&
                    i-p->requests[pending-1].window<SP_TTL;
    int near=d->public_label>=0 && distance<=c->watch[proposed] && d->available;
    int observable=!(row.reasons & (SP_SHAPE | SP_NOISE)) && row.clutter<c->clutter_cut[s.expert];
    if (near && observable) {
        p->last_seen[cell]=(uint8_t)i;
        if (recent && !outstanding && i+BF_DELAY+2<BF_HORIZON && p->active<p->cap-p->reserve) {
            d->query_probability=.5f;
            if (row.uniform<UINT32_C(0x80000000)) {
                issue(p,i,cell,0,d->query_probability,&d->ticket);
                p->pending[cell]=p->spent;
                ++p->active;
            }
        }
    }
    /* Score then update. A noisy or fall-like report supplies no null evidence.
     * The diagnostic can silence prompts and leaves the frozen action untouched. */
    if (band!=2 && d->fall_score<.45f && p->shape_run<3) {
        p->clutter=sp_max(0,.75f*p->clutter+x[43]-c->clutter_cut[s.expert]*.25f);
        d->updated=1;
    }
    p->labels[i]=(int8_t)d->public_label;
    if (d->public_label>=0) p->accepted|=UINT64_C(1)<<i;
    ++p->windows;
    d->queries=p->spent;
    *out=row;
    return 1;
}

int sp_audit(sp_policy *p, bf_ticket *out)
{
    if (!p || !out || p->windows!=BF_HORIZON || p->audit>=p->reserve) return 0;
    if (!p->audit) p->audit_remaining=p->accepted;
    unsigned n=0;
    for (uint64_t mask=p->audit_remaining;mask;mask&=mask-1) ++n;
    if (!n) return 0;
    unsigned rank;
    if (!p->audit) {
        unsigned choices=p->reserve>=2 && n>=2 ? n*(n-1) : n;
        unsigned pair=(next(p->audit_rng)-1)%choices;
        rank=pair%n;
        p->audit_rng=pair/n+1;
    } else rank=p->audit_rng-1;
    for (unsigned i=0;i<BF_HORIZON;++i) {
        uint64_t bit=UINT64_C(1)<<i;
        if (!(p->audit_remaining & bit)) continue;
        if (rank) { --rank; continue; }
        issue(p,i,2u*(unsigned)p->labels[i],1,sp_div(1,n),out);
        p->audit_remaining^=bit;
        ++p->audit;
        return 1;
    }
    return 0;
}

sp_receipt sp_reply(sp_policy *p, unsigned id, int label, int adjudicated, unsigned now, int prior)
{
    if (!p || !id || id>p->spent || label < -1 || label > 3 ||
        (adjudicated!=0 && adjudicated!=1)) return SP_BAD_REPLY;
    sp_request *r=&p->requests[id-1];
    unsigned issued=(r->flags & REQUEST_AUDIT) ? BF_HORIZON : r->window;
    if (r->flags & REQUEST_ANSWERED) return SP_DUPLICATE;
    if (now<issued+BF_DELAY) return SP_EARLY;
    if (now>=issued+SP_RECEIPT_HORIZON) return SP_EXPIRED;
    r->flags|=REQUEST_ANSWERED;
    r->label=(int8_t)label;
    if (!adjudicated) return SP_UNADJUDICATED;
    if (r->flags & REQUEST_AUDIT) return SP_AUDIT_RECEIVED;
    if (prior) return SP_PRIOR_EPOCH;
    if (r->generation!=p->generation) return SP_SUPERSEDED;
    if (now>=issued+SP_TTL) return SP_EXPIRED;
    if ((int)(r->cell/2)!=label) r->flags|=REQUEST_CONTRADICTION;
    return SP_WITNESS;
}
