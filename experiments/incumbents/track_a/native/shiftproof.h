#ifndef SHIFTPROOF_H
#define SHIFTPROOF_H
#include <stddef.h>
#include <stdint.h>

enum { SP_TONES=52, SP_EDGES=50, SP_CHANNELS=8, SP_WINDOW=32, SP_DIM=12,
       SP_DYNAMIC=8, SP_STATIC=4, SP_CLASSES=4, SP_MAX_AUDIT=64,
       SP_ABSTAIN=-1, SP_SHIFT=-2 };
typedef struct { float re, im; } sp_iq;
typedef struct {
    float samples[SP_WINDOW][SP_CHANNELS];
    float shape[SP_WINDOW][SP_STATIC];
    uint8_t valid[SP_WINDOW];
    unsigned head, count;
} sp_state;
typedef struct {
    float centers[SP_CLASSES][SP_DYNAMIC], reference[SP_CLASSES][SP_DYNAMIC];
    float scale[SP_DYNAMIC];
    float location[SP_STATIC], spread[SP_STATIC], basis[2][SP_STATIC];
    float q, shift_q;
    uint32_t spent;
    int32_t unknown_lock;
} sp_model;
typedef struct {
    float scores[SP_CLASSES], score, shift_score, drift, live_q;
    int32_t raw, decision, set_mask;
} sp_result;

/* Input is [-26..-1,+1..+26]. A zero IQ pair denotes an erased tone. */
int sp_sanitize(const sp_iq frame[SP_TONES], float phase[SP_EDGES],
                float log_ratio[SP_EDGES], uint8_t valid[SP_EDGES]);
void sp_reset(sp_state *s);
void sp_push(sp_state *s, const sp_iq frame[SP_TONES]);
/* T = 8, 16 or 32 uniform time slots. Push an erased frame for a missed slot. */
int sp_features(const sp_state *s, unsigned t, float out[SP_DIM]);
int sp_window(const sp_iq *frames, unsigned t, float out[SP_DIM]);
/* Loaded models need four finite centers, positive scales and spreads, two
   orthonormal source directions, and independent split-calibration quantiles.
   rate in [0,1]; 0 reads without adaptation. Outputs refer to pre-update state. */
void sp_predict(sp_model *m, const float x[SP_DIM], float rate, sp_result *out);
/* Entire independent labeled block or nothing. Lifetime cap includes all prior audits.
   A block containing label -1 is charged and latches SHIFT until a fresh known-only
   audit succeeds. Returns number consumed, or -1 on invalid/over-budget input. */
int sp_recalibrate(sp_model *m, const float *x, const int32_t *labels, size_t n,
                   uint32_t cap, float alpha, float shift_alpha);
#endif
