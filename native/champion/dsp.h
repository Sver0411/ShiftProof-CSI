#ifndef SP_DSP_H
#define SP_DSP_H

#include <stdint.h>
#include "../finalist_features.h"

typedef struct {
    float base[BF_SLOTS][6], power_shape[BF_SLOTS][6], inc[BF_SLOTS];
    float previous_re[6][4], previous_im[6][4], previous_energy[2];
    float previous_edge[4], previous_robust[6], anchor[6], coeff;
    float dispersion, valid_triples, edge_shape[2];
    float step_sum[2], step_max[2], edge_max[2], robust_sum[2], robust_max[2];
    float residual_sum, residual_max, total;
    uint8_t valid[BF_SLOTS], count, previous_valid, observed, pairs;
} sp_window;

void sp_reset(sp_window *w);
/* Occupied tone bit order is -26..-1,+1..+26. NULL wire is a slot erasure.
 * The HT20 first-word mask is applied before this call. */
int sp_push(sp_window *w, const int8_t wire[128], uint64_t tone_mask, float out[BF_FEATURES]);
#endif
