/* Test harness only. The shipped runtime uses one frame at a time. */
#include "firmware.h"
#include "model_4100.h"
#include <math.h>
#include <string.h>

int test_batch(const double *h, size_t n, double *out)
{
    sp_window w = {0};
    sp_complex frame[SP_TONES];
    for (size_t i = 0; i < n; ++i) {
        for (int t = 0; t < SP_WINDOW; ++t) {
            for (int k = 0; k < SP_TONES; ++k) {
                frame[k] = (sp_complex){h[0], h[1]};
                h += 2;
            }
            if (sp_push(&w, frame, out) != (t == SP_WINDOW-1)) return 0;
        }
        out += SP_FEATURES;
    }
    return 1;
}

int test_gate(const double *x, size_t n, double *score, unsigned *mask, int *decision)
{
    for (size_t i = 0; i < n; ++i) {
        sp_scores sc;
        if (!sp_score(&sp_demo_model, x + i*SP_FEATURES, &sc)) return 0;
        memcpy(score, sc.class_score, sizeof(sc.class_score));
        score[SP_CLASSES] = sc.shift;
        score += SP_CLASSES + 1;
        decision[i] = sp_predict(&sc, sp_demo_model.qclass, sp_demo_model.qshift, mask+i);
    }
    return 1;
}

int test_session(const double *x, const int *y, size_t n, int *decisions, unsigned *masks, double *summary)
{
    sp_session s;
    if (!sp_session_init(&s, &sp_demo_model)) return 0;
    for (size_t i = 0; i < n; ++i)
        decisions[i] = sp_observe(&s, &sp_demo_model, x + i*SP_FEATURES, y[i], masks+i);
    summary[0] = s.stage;
    summary[1] = s.labels_used;
    summary[2] = s.qclass;
    summary[3] = s.qshift;
    return 1;
}

int test_parse(const char *row, size_t len, int64_t *meta, double *tones)
{
    sp_packet p;
    enum sp_parse_result status = sp_parse_csv(row, len, &p);
    if (status != SP_PARSE_OK) return (int)status;
    meta[0] = p.sequence;
    meta[1] = p.timestamp_us;
    meta[2] = p.channel;
    meta[3] = sp_profile_supported(&p);
    meta[4] = p.iq[0];
    meta[5] = p.iq[127];
    sp_complex frame[SP_TONES];
    if (sp_packet_frame(&p, frame)) {
        for (unsigned i = 0; i < SP_TONES; ++i) {
            tones[2*i] = frame[i].re;
            tones[2*i+1] = frame[i].im;
        }
    }
    return 0;
}

int test_edges(void)
{
    sp_firmware fw = {0};
    sp_packet p = {.payload_length = 128, .channel = 6, .timestamp_us = UINT32_MAX - 1};
    if (!sp_firmware_init(&fw, &sp_demo_model, p.mac, 6)) return 0;
    if (sp_firmware_packet(&fw, &p) != 0 || fw.window.count != 1) return 0;
    if (sp_firmware_packet(&fw, &p) != -1 || fw.window.count != 1) return 0;
    p.timestamp_us += 250000;
    if (sp_firmware_packet(&fw, &p) != 0 || fw.window.count != 2) return 0;
    p.timestamp_us += 750000;
    if (sp_firmware_packet(&fw, &p) != 0 || fw.window.count != 1) return 0;
    p.channel = 11;
    if (sp_firmware_packet(&fw, &p) != -1) return 0;
    p.channel = 6;
    p.mac[3] = 7;
    if (sp_firmware_packet(&fw, &p) != -1) return 0;
    fw.frame[0].re = NAN;
    if (sp_push(&fw.window, fw.frame, fw.features) != -1 || fw.window.count != 1) return 0;
    sp_scores sc = {{0, 0, 2, 2}, 1};
    unsigned mask = 0;
    if (sp_predict(&sc, 0, 1, &mask) != SP_ABSTAIN || mask != 3) return 0;
    if (sp_predict(&sc, -1, 1, &mask) != SP_ABSTAIN || mask != 0) return 0;
    if (sp_predict(&sc, 0, 0, &mask) != SP_SHIFT || mask != 3) return 0;
    return 1;
}
