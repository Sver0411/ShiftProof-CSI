#include <assert.h>
#include "arithmetic.h"
#include "dsp.h"
#include "policy.h"
#include "serial.h"
#include "final_receiver.h"
#include "champion_model.h"

static int parse(const unsigned char *bytes, size_t n, sp_message *out)
{
    sp_serial parser={0};
    int decoded=0;
    for (size_t i=0;i<n;++i) decoded+=sp_serial_byte(&parser,bytes[i],out);
    return decoded;
}

#define PARSE(s) parse((const unsigned char *)(s),sizeof(s)-1,&message)

static void serial(void)
{
    sp_message message;
    assert(PARSE("REPLY,18446744073709551615,4294967295,24,-1,1\r\n")==1);
    assert(message.boot==UINT64_MAX && message.epoch==UINT32_MAX && message.id==24 &&
           message.label==-1 && message.adjudicated==1);
    assert(!PARSE("REPLY,18446744073709551616,4294967295,24,-1,1\n"));
    assert(!PARSE("REPLY,2,4294967296,24,-1,1\n"));
    assert(!PARSE("REPLY,2,1,25,-1,1\n"));
    assert(!PARSE("REPLY,2,1,1,-2,1\n"));
    assert(!PARSE("REPLY,2,1,1,4,1\n"));
    assert(!PARSE("REPLY,2,1,1,+1,1\n"));
    assert(!PARSE("REPLY,2,1,1,1,1 trailing\n"));
    assert(!PARSE("REPLY,2,1,1,1,1\0\n"));
    assert(!PARSE("REPLY,2,1,1,1,1\r\r\n"));
    assert(PARSE("REPLY,5555555555555555555555555555555555555555555555555555555555,1,1,1,1\n"
                 "REPLY,2,3,4,0,0\n")==1);
    assert(sp_next_epoch(UINT32_MAX)==1 && sp_next_epoch(0)==1 && sp_next_epoch(1)==2);
}

static void receipts(void)
{
    sp_policy p;
    for (unsigned cap=0;cap<=BF_LIMIT;++cap) {
        assert(sp_policy_init(&p,cap,11,23,UINT32_MAX));
        /* The staged ticket records exercise receipt routing without requiring
         * particular source model scores. The first class/quality cell is 0. */
        p.spent=(uint8_t)cap;
        for (unsigned j=0;j<cap;++j) p.requests[j]=(sp_request){(uint8_t)j,1,0,0,-1};
        assert(sp_reply(&p,0,1,1,9,0)==SP_BAD_REPLY);
        if (!cap) continue;
        assert(sp_reply(&p,1,1,1,2,0)==SP_EARLY);
        assert(sp_reply(&p,1,1,0,3,0)==SP_UNADJUDICATED);
        assert(sp_reply(&p,1,1,1,4,0)==SP_DUPLICATE);
        if (cap>=2) {
            assert(sp_reply(&p,2,1,1,40,0)==SP_EXPIRED);
            assert(sp_reply(&p,2,1,1,41,0)==SP_DUPLICATE);
        }
        if (cap>=3) assert(sp_reply(&p,3,1,1,66,1)==SP_EXPIRED);
        if (cap>=4) assert(sp_reply(&p,4,1,1,64,1)==SP_PRIOR_EPOCH);
        if (cap>=5) {
            ++p.generation;
            assert(sp_reply(&p,5,1,1,7,0)==SP_SUPERSEDED);
        }
    }

    assert(sp_policy_init(&p,8,23,31,2));
    p.windows=BF_HORIZON;
    p.accepted=(UINT64_C(1)<<1)|(UINT64_C(1)<<42);
    p.labels[1]=0;
    p.labels[42]=1;
    bf_ticket a,b;
    assert(sp_audit(&p,&a) && sp_audit(&p,&b) && !sp_audit(&p,&a));
    assert(a.window!=b.window);
    assert(sp_reply(&p,b.id,1,1,66,1)==SP_EARLY);
    assert(sp_reply(&p,b.id,1,1,67,1)==SP_AUDIT_RECEIVED);
    assert(sp_reply(&p,b.id,1,1,68,1)==SP_DUPLICATE);
    assert(sp_reply(&p,a.id,0,1,128,1)==SP_EXPIRED);

    assert(sp_policy_init(&p,8,23,31,3));
    float x[BF_DIM]={0};
    x[22]=.05f; x[42]=.05f; x[45]=x[46]=1;
    sp_calibration calibration=sp_source_calibration;
    calibration.fall=-100; /* force a fall gate, with a reproducible class-local test */
    p.windows=7;
    p.spent=2;
    p.requests[0]=(sp_request){1,1,0,6,-1};
    p.requests[1]=(sp_request){2,1,0,6,-1};
    assert(sp_reply(&p,2,0,1,5,0)==SP_WITNESS);
    assert(sp_reply(&p,1,0,1,7,0)==SP_WITNESS);
    sp_result row;
    assert(sp_step(&p,&bf_source_model,&calibration,x,&row));
    assert(row.cell==6 && row.decision.public_label==BF_WITHHOLD && (row.reasons&SP_QUARANTINE));
    p.windows=13; /* first witness expires at issue+12 despite the newer reply */
    assert(sp_step(&p,&bf_source_model,&calibration,x,&row));
    assert(row.decision.public_label==3 && !(row.reasons&SP_QUARANTINE));
}

static void signed_boundaries(void)
{
    assert(sp_bits(sp_div(1,2))==UINT32_C(0x3f000000));
    assert(sp_bits(sp_div(-1,3))==UINT32_C(0xbeaaaaab));
    assert(sp_bits(sp_atan2(0,-1))==UINT32_C(0x40490fdb));
    bf_model model=bf_source_model;
    memset(model.weight,0,sizeof model.weight);
    memset(model.bias,0,sizeof model.bias);
    memset(model.tree_dims,0,sizeof model.tree_dims);
    memset(model.tree_cuts,0,sizeof model.tree_cuts);
    model.tree_cuts[0][0]=-98;
    float z[BF_DIM]={0},logits[BF_HEADS];
    uint8_t leaves[56];
    for (int step=-1;step<=1;++step) {
        z[0]=(-3136+step)*0x1p-12f;
        sp_logits(&model,0,z,logits,leaves);
        assert((leaves[0]>=4)==(step>0));
    }

    sp_window window;
    sp_reset(&window);
    float x[BF_FEATURES];
    int8_t packet[128];
    memset(packet,0x80,sizeof packet);
    for (unsigned t=0;t<BF_SLOTS;++t) {
        uint64_t mask=((UINT64_C(1)<<52)-1)^(UINT64_C(1)<<26);
        assert(sp_push(&window,t==15 ? NULL : packet,mask,x)==(t==BF_SLOTS-1));
    }
    assert(x[47]==1.f/32 && x[46]==sp_div(29,31) && x[18]==0);
    for (unsigned j=0;j<BF_FEATURES;++j) assert(sp_finite(x[j]));
}

int main(void)
{
    serial();
    receipts();
    signed_boundaries();
    return 0;
}
