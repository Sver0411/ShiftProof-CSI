/* Host-only instrumentation. Compile separately from the ISO C11 runtime. */
#if defined(__APPLE__)
#define _DARWIN_C_SOURCE
#else
#define _POSIX_C_SOURCE 200809L
#endif
#include "firmware.h"
#include "model_4100.h"
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#if defined(__APPLE__)
#include <malloc/malloc.h>
static int64_t heap_bytes(void)
{
    malloc_statistics_t stats;
    malloc_zone_statistics(NULL, &stats);
    return (int64_t)stats.size_in_use;
}
#elif defined(__GLIBC__) && __GLIBC_PREREQ(2,33)
#include <malloc.h>
static int64_t heap_bytes(void) { return (int64_t)mallinfo2().uordblks; }
#else
static int64_t heap_bytes(void) { return -1; }
#endif

static double micros(void)
{
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC, &t)) return -1.0;
    return (double)t.tv_sec * 1e6 + (double)t.tv_nsec * 1e-3;
}

/* Fixed host fixtures and timer samples are benchmark-only storage. */
enum { BATCHES = 101, WINDOWS_PER_BATCH = 24 };
static char rows[32][1024];
static size_t lengths[32];
static sp_complex fixed_frames[32][SP_TONES];
static sp_firmware fw;
static volatile double sink;

static int make_fixture(void)
{
    for (unsigned t = 0; t < 32; ++t) {
        size_t used = (size_t)snprintf(rows[t], sizeof(rows[t]),
            "CSI_DATA,%u,0a:0b:0c:0d:0e:0f,-46,11,0,0,0,0,0,0,0,0,0,-95,0,6,0,%u,0,96,0,128,0,\"[",
            t, t * 250000);
        for (int j = 0; j < 128; ++j)
            used += (size_t)snprintf(rows[t] + used, sizeof(rows[t]) - used,
                "%s%d", j ? "," : "", ((j * 31 + (int)t * 7) % 111) - 54);
        memcpy(rows[t] + used, "]\"", 2);
        lengths[t] = used + 2;
        sp_packet packet;
        if (sp_parse_csv(rows[t], lengths[t], &packet) != SP_PARSE_OK ||
            !sp_packet_frame(&packet, fixed_frames[t])) return 0;
    }
    return 1;
}

static int run(int serial, int n, uint32_t *time_us)
{
    for (int w = 0; w < n; ++w) {
        for (unsigned t = 0; t < 32; ++t) {
            int ready;
            if (serial) {
                if (sp_parse_csv(rows[t], lengths[t], &fw.packet) != SP_PARSE_OK) return 0;
                /* Looping the fixture models a continuous 4 Hz stream. */
                fw.packet.timestamp_us = *time_us;
                *time_us += 250000u;
                ready = sp_firmware_packet(&fw, &fw.packet);
            } else {
                ready = sp_push(&fw.window, fixed_frames[t], fw.features);
            }
            if (ready != (t == 31)) return 0;
        }
        sp_label decision = sp_observe(&fw.session, &sp_demo_model, fw.features, w % 4, NULL);
        if (decision == SP_INVALID) return 0;
        sink += fw.features[8] + (double)decision;
    }
    return 1;
}

int main(void)
{
    const uint8_t mac[6] = {10, 11, 12, 13, 14, 15};
    double timings[2][BATCHES];
    uint32_t ts = 0;
    if (!make_fixture()) return 1;
    if (!sp_firmware_init(&fw, &sp_demo_model, mac, 6) || !run(1, 32, &ts)) return 1;
    (void)heap_bytes();
    int64_t before = heap_bytes();
    for (unsigned path = 0; path < 2; ++path) {
        if (!sp_firmware_init(&fw, &sp_demo_model, mac, 6)) return 1;
        for (int i = 0; i < BATCHES; ++i) {
            double start = micros();
            if (!run((int)path, WINDOWS_PER_BATCH, &ts)) return 1;
            timings[path][i] = (micros() - start) / WINDOWS_PER_BATCH;
        }
    }
    int64_t after = heap_bytes();
    printf("sizes %zu %zu %zu %zu %zu %zu\n", sizeof(fw), sizeof(sp_window),
        sizeof(sp_session), sizeof(sp_model), sizeof(sp_packet), sizeof(sp_complex) * SP_TONES);
    printf("heap %" PRId64 " %" PRId64 "\n", before, after);
    for (unsigned path = 0; path < 2; ++path) {
        printf("%s", path ? "serial" : "kernel");
        for (int i = 0; i < BATCHES; ++i) printf(" %.6f", timings[path][i]);
        putchar('\n');
    }
    return 0;
}
