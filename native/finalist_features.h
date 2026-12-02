#ifndef BF_FINALIST_FEATURES_H
#define BF_FINALIST_FEATURES_H
#include <stdint.h>

enum { BF_TONES = 52, BF_SLOTS = 32, BF_FEATURES = 48 };
typedef struct { float re, im; } bf_iq;
typedef struct {
    /* Circular buffer. A report consumes all 32 slots in time order. */
    float base[BF_SLOTS][6], edge[BF_SLOTS][4], robust[BF_SLOTS][6];
    float power_shape[BF_SLOTS][6];
    uint8_t valid[BF_SLOTS], count, previous_valid;
    float dispersion, valid_triples, edge_shape[2];
    float previous_re[6][4], previous_im[6][4], previous_energy[2];
} bf_window;

void bf_reset(bf_window *w);
/* Signed carriers -26..-1,+1..+26 at 4 Hz. NULL frame = erased slot.
 * Returns 1 every 32 slots, 0 while collecting, -1 for invalid arguments.
 * Preserve the state across reports for the aligned 64-slot respiration head. */
int bf_push(bf_window *w, const bf_iq frame[BF_TONES], float out[BF_FEATURES]);
#endif
