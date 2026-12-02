#ifndef SP_POLICY_H
#define SP_POLICY_H

#include "scoring.h"

enum { SP_TTL = 12, SP_RECEIPT_HORIZON = 64, SP_CELLS = 8 };
enum { SP_ERASURE = 1, SP_WEAK = 2, SP_SHAPE = 4, SP_NOISE = 8, SP_QUARANTINE = 16 };

typedef enum {
    SP_BAD_REPLY, SP_EARLY, SP_DUPLICATE, SP_EXPIRED, SP_PRIOR_EPOCH,
    SP_AUDIT_RECEIVED, SP_UNADJUDICATED, SP_SUPERSEDED, SP_WITNESS
} sp_receipt;

typedef struct {
    float fall, routine[3];
    float shape_anchor[4], shape_scale[4], shape_basis[2][4], shape_cut;
    float weak_floor, clutter_cut[2], watch[4];
    /* Affine correctness readout per routine class, fitted on its own rooms. */
    float correctness[3][4];
} sp_calibration;

typedef struct {
    uint8_t window, generation, flags, cell;
    int8_t label;
} sp_request;

typedef struct {
    uint32_t epoch, active_rng, audit_rng;
    uint64_t accepted, audit_remaining;
    uint8_t windows, cap, reserve, spent, active, audit, generation;
    uint8_t band, shape_run, last_seen[SP_CELLS], pending[SP_CELLS];
    int8_t labels[BF_HORIZON];
    sp_request requests[BF_LIMIT];
    float clutter;
} sp_policy;

typedef struct {
    bf_decision decision;
    float routine_score, shape, clutter, gate_distance;
    uint32_t uniform;
    uint8_t reasons, proposed, cell;
} sp_result;

int sp_policy_init(sp_policy *p, unsigned cap, uint32_t rng, uint32_t audit, uint32_t epoch);
int sp_step(sp_policy *p, const bf_model *m, const sp_calibration *c,
            const float x[BF_DIM], sp_result *out);
int sp_audit(sp_policy *p, bf_ticket *out);
sp_receipt sp_reply(sp_policy *p, unsigned id, int label, int adjudicated, unsigned now, int prior);
#endif
