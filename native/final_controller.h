#ifndef BF_FINAL_CONTROLLER_H
#define BF_FINAL_CONTROLLER_H
#include <stdint.h>

enum { BF_DIM = 48, BF_HEADS = 6, BF_BASIS = 2, BF_LIMIT = 24, BF_HORIZON = 64,
       BF_DELAY = 3, BF_DISAGREE = 1, BF_UNIFORM = 2, BF_TIMED = 3,
       BF_ACTIVE = 1, BF_AUDIT = 2, BF_UNAVAILABLE = -2, BF_WITHHOLD = -1 };

typedef struct {
    float unit[BF_DIM], mean[BF_DIM], scale[BF_DIM], anchor[BF_DIM], variance[BF_DIM];
    float weight[2][BF_HEADS][BF_BASIS][BF_DIM], bias[2][BF_HEADS];
    float quality_weight[6], quality_cut, unavailable_cut, shift_cut;
    float activity_cut[3], fall_cut, class_fall_cut;
    uint8_t tree_dims[56][7];
    int16_t tree_cuts[56][7];
    int8_t tree_leaves[56][8][6];
    uint8_t has_trees;
    uint8_t noise;
} bf_model;

typedef struct {
    uint32_t epoch;
    unsigned id, window, kind;
    float probability;
} bf_ticket;

typedef struct {
    int raw, public_label, activity_raw, available, expert, aligned, updated, disagreement;
    float confidence, activity_score, fall_score, short_score, long_score, quality, shift, query_probability;
    unsigned generation, queries;
    bf_ticket ticket;
} bf_decision;

typedef struct {
    unsigned window, kind, generation;
    int predicted, short_fall, long_fall, answered, label;
    float probability;
} bf_request;

typedef struct {
    float mean[BF_DIM], second[BF_DIM];
    uint32_t epoch, active_rng, audit_rng;
    unsigned windows, cap, reserve, spent, active, audit, generation;
    unsigned updates, streak, issued_generation[4], wrong[4], correct[4];
    unsigned short_votes, long_votes, last_vote;
    int prev_quality, align, fall_head, query_mode;
    uint64_t accepted, audit_remaining;
    int8_t public_labels[BF_HORIZON];
    bf_request requests[BF_LIMIT];
} bf_session;

/* One epoch covers up to 64 non-overlapping decisions. Default is diagonal
 * alignment, separate fall head, delayed disagreement policy. All storage is
 * caller-owned. Input and model coordinates use the finalist's 48-float ABI. */
int bf_init(bf_session *s, const bf_model *model, unsigned cap, uint32_t seed, uint32_t audit_seed, uint32_t epoch);
int bf_step(bf_session *s, const bf_model *model, const float features[BF_DIM], bf_decision *out);
/* label is 0..3 or -1 for a confirmed unknown; no response is no call.
 * Return 0 for invalid/early/stale/duplicate replies. An expired generation's
 * valid receipt is recorded without changing current thresholds. */
int bf_reply(bf_session *s, uint32_t epoch, unsigned ticket, int label);
/* End-of-session draw without replacement from all issued public decisions.
 * Call after exactly 64 decisions until 0. This never changes a decision. */
int bf_audit(bf_session *s, bf_ticket *out);
#endif
