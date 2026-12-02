#include "finalist_features.h"
/* Host-only binding. Production takes one signed-carrier slot at a time. */
int bf_test_sequence(const bf_iq *iq, unsigned windows, float *out)
{
    bf_window state;
    bf_reset(&state);
    for (unsigned w=0;w<windows;++w) {
        for (unsigned t=0;t<BF_SLOTS;++t) {
            int rc=bf_push(&state,iq,out);
            if (rc!=(t==BF_SLOTS-1)) return 0;
            iq+=BF_TONES;
        }
        out+=BF_FEATURES;
    }
    return 1;
}

int bf_test_invalid(void)
{
    bf_window s;
    float out[BF_FEATURES];
    bf_reset(&s);
    if (bf_push(&s,0,out)!=0 || s.count!=1) return 0;
    return bf_push(&s,0,0)==-1 && s.count==1;
}
