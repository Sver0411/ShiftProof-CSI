#ifndef SP_SCORING_H
#define SP_SCORING_H

#include "../final_controller.h"

typedef struct {
    float z[BF_DIM];
    float logits[BF_HEADS];
    float quality, shift;
    int available, expert;
    uint8_t leaves[56];
} sp_scores;

void sp_observe(const bf_model *m, const float x[BF_DIM], sp_scores *scores);
void sp_logits(const bf_model *m, int expert, const float z[BF_DIM],
               float logits[BF_HEADS], uint8_t leaves[56]);
int sp_best(const float logits[BF_HEADS], int classes);

/* Diagnostic replay of the historical policy with canonical arithmetic.
 * The production policy has a distinct, compact reply state machine. */
int sp_legacy_init(bf_session *s, const bf_model *m, unsigned cap,
                   uint32_t rng, uint32_t audit, uint32_t epoch);
int sp_legacy_step(bf_session *s, const bf_model *m, const float x[BF_DIM],
                   bf_decision *d, uint8_t leaves[112]);
int sp_legacy_reply(bf_session *s, uint32_t epoch, unsigned id, int label);
int sp_legacy_audit(bf_session *s, bf_ticket *out);
#endif
