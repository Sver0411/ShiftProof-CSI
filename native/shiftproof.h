#ifndef SHIFTPROOF_H
#define SHIFTPROOF_H
#include <stddef.h>
#include <stdint.h>

enum {
    SP_TONES = 52, SP_WINDOW = 32, SP_BINS = 7, SP_CHANNELS = 6,
    SP_FEATURES = 20, SP_CLASSES = 4, SP_PILOT = 5, SP_BUDGET = 24
};
typedef struct { double re, im; } sp_complex;
typedef struct {
    double s1[SP_CHANNELS][SP_BINS], s2[SP_CHANNELS][SP_BINS];
    double previous[SP_CHANNELS], diff_sum[2], diff_max[2];
    unsigned count;
} sp_window;
typedef struct {
    double mean[SP_FEATURES], scale[SP_FEATURES], centroids[SP_CLASSES][SP_FEATURES];
    double qclass, qshift;
} sp_model;

typedef enum { SP_PILOTING, SP_AUDITING, SP_READY, SP_LOCKED } sp_stage;
typedef enum {
    SP_QUIET = 0, SP_RESPIRATION = 1, SP_WALK = 2, SP_FALL = 3,
    SP_ABSTAIN = -1, SP_SHIFT = -2, SP_PENDING = -3, SP_UNKNOWN = -4,
    SP_INVALID = -5
} sp_label;
typedef struct {
    double qclass, qshift, label_scores[SP_BUDGET], shift_scores[SP_BUDGET];
    unsigned pilot_seen, pilot_alarms, labels_used, unknown_seen;
    sp_stage stage;
} sp_session;
typedef struct { double class_score[SP_CLASSES], shift; } sp_scores;

void sp_window_reset(sp_window *w);
/* One finite complex frame, sorted -26..-1,+1..+26. Exact zeros denote
 * missing tones. Returns 0 while collecting, 1 on a complete window,
 * -1 on invalid input. A completed window automatically resets. */
int sp_push(sp_window *w, const sp_complex frame[SP_TONES], double out[SP_FEATURES]);

/* Returns 1 for a valid model, 0 otherwise. The caller owns a single
 * immutable model object shared across sessions. scale is a std divisor. */
int sp_session_init(sp_session *s, const sp_model *model);
int sp_score(const sp_model *model, const double x[SP_FEATURES], sp_scores *out);
sp_label sp_predict(const sp_scores *sc, double qclass, double qshift, unsigned *set_mask);

/* One disjoint pilot/audit/evaluation window per call. During auditing only,
 * pass its manually obtained class index, or SP_UNKNOWN for a new class.
 * All other phases ignore audited_label and consume no label. Invalid
 * inputs preserve session state. The only way to rearm is an explicit init. */
sp_label sp_observe(sp_session *s, const sp_model *model, const double x[SP_FEATURES],
                    int audited_label, unsigned *set_mask);
#endif
