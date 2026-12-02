/* Test instrumentation and benchmark only. */
#define _POSIX_C_SOURCE 200809L
#include "final_receiver.h"
#include "final_controller.h"
#include "final_model.h"
#include <stdlib.h>
#include <string.h>
#include <time.h>

static bf_mailbox box;
static bf_window win;
static bf_session ses;
static uint32_t ts;
static unsigned calls;
static const uint8_t mac[6]={2,0,0,0,0,1};

static uint64_t ns(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC,&t);
    return (uint64_t)t.tv_sec*1000000000u+(uint64_t)t.tv_nsec;
}
void *probe_malloc(size_t n) {++calls;return malloc(n);}
void *probe_calloc(size_t n,size_t k) {++calls;return calloc(n,k);}
void *probe_realloc(void *p,size_t n) {++calls;return realloc(p,n);}
void probe_free(void *p) {++calls;free(p);}
void *probe_aligned_alloc(size_t a,size_t n) {
    ++calls;
    void *p=NULL;
    return posix_memalign(&p,a,n)==0?p:NULL;
}
unsigned direct_allocations(void) {return calls;}
int replay_init(unsigned seed,unsigned audit) {
    ts=UINT32_MAX-100000;
    bf_reset(&win);
    return bf_mailbox_init(&box,mac,6,0) && bf_init(&ses,&bf_source_model,8,seed,audit,17);
}
int replay_step(const int8_t raw[32][128],const uint8_t present[32],float *x,bf_decision *d,uint64_t *times) {
    uint64_t start=ns();
    bf_iq frame[52];
    for (unsigned i=0;i<32;i++) {
        uint64_t tick=ns();
        bf_packet p={.length=128,.channel=6,.sig_mode=1,.timestamp=ts};
        if (present[i]) {
            memcpy(p.mac,mac,6);
            memcpy(p.iq,raw[i],128);
            if (!bf_offer(&box,&p,box.next_slot*BF_SLOT_US+200)) return 0;
        }
        int got=bf_take(&box,&p);
        if (got!=present[i]) return 0;
        if (got) bf_decode(&p,frame);
        if (bf_push(&win,got ? frame : NULL,x)!=(i==31)) return 0;
        ts+=BF_SLOT_US;
        times[i]=ns()-tick;
    }
    if (!bf_step(&ses,&bf_source_model,x,d)) return 0;
    times[32]=ns()-start;
    return 1;
}
int replay_reply(unsigned epoch,unsigned id,int label) {return bf_reply(&ses,epoch,id,label);}
int replay_audit(bf_ticket *t) {return bf_audit(&ses,t);}
int replay_edges(void) {
    bf_mailbox b;
    bf_packet p={.length=128,.channel=6,.sig_mode=1,.timestamp=UINT32_MAX-100000},q;
    memcpy(p.mac,mac,6);
    if (!bf_mailbox_init(&b,mac,6,0) || !bf_offer(&b,&p,10) || bf_offer(&b,&p,20)) return 0;
    --p.timestamp;
    if (bf_offer(&b,&p,30)) return 0;
    p.timestamp+=2;
    if (!bf_offer(&b,&p,40) || b.replaced!=1) return 0;
    p.timestamp=400;
    if (!bf_offer(&b,&p,BF_SLOT_US+10) || !bf_take(&b,&q) || q.timestamp!=UINT32_MAX-99999) return 0;
    if (!bf_take(&b,&q) || q.timestamp!=400) return 0;
    p.timestamp+=BF_SLOT_US; p.secondary=1;
    if (bf_offer(&b,&p,2*BF_SLOT_US)) return 0;
    p.secondary=0; p.rx_state=1;
    if (bf_offer(&b,&p,2*BF_SLOT_US)) return 0;
    p.rx_state=0; p.length=256;
    if (bf_offer(&b,&p,2*BF_SLOT_US)) return 0;
    p.length=128; p.mac[0]=1;
    if (bf_offer(&b,&p,2*BF_SLOT_US)) return 0;
    p.mac[0]=2; p.channel=4;
    if (bf_offer(&b,&p,2*BF_SLOT_US)) return 0;
    p.channel=6;
    for (unsigned i=0;i<10000;i++) if (bf_take(&b,&q)) return 0;
    p.timestamp=10;
    if (!bf_offer(&b,&p,b.next_slot*BF_SLOT_US+10) || !bf_take(&b,&q)) return 0;
    p.timestamp+=BF_SLOT_US;
    if (!bf_offer(&b,&p,b.next_slot*BF_SLOT_US+10)) return 0;
    p.timestamp+=2*BF_SLOT_US;
    if (!bf_offer(&b,&p,(b.next_slot+2)*BF_SLOT_US+10) || bf_take(&b,&q) ||
        bf_take(&b,&q) || !bf_take(&b,&q) || b.evicted!=1) return 0;
    return b.filtered==5 && b.stale==2;
}
