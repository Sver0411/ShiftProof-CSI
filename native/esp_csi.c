#include "esp_csi.h"

#include <string.h>

typedef struct {
    const char *at;
    const char *end;
} cursor;

static int take(cursor *c, char token)
{
    if (c->at == c->end || *c->at != token) return 0;
    ++c->at;
    return 1;
}

static void spaces(cursor *c)
{
    while (c->at != c->end && (*c->at == ' ' || *c->at == '\t')) ++c->at;
}

static int number(cursor *c, int64_t *value)
{
    int negative;
    int64_t v = 0;
    spaces(c);
    negative = take(c, '-');
    if (c->at == c->end || *c->at < '0' || *c->at > '9') return 0;
    do {
        v = 10 * v + (*c->at++ - '0');
        if (v > UINT32_MAX) return 0;
    } while (c->at != c->end && *c->at >= '0' && *c->at <= '9');
    spaces(c);
    *value = negative ? -v : v;
    return 1;
}

static int nibble(char ch)
{
    if (ch >= '0' && ch <= '9') return ch - '0';
    if (ch >= 'a' && ch <= 'f') return ch - 'a' + 10;
    if (ch >= 'A' && ch <= 'F') return ch - 'A' + 10;
    return -1;
}

static int mac_address(cursor *c, uint8_t out[6])
{
    for (size_t i = 0; i < 6; ++i) {
        if (c->end - c->at < 2) return 0;
        int hi = nibble(*c->at++), lo = nibble(*c->at++);
        if (hi < 0 || lo < 0) return 0;
        out[i] = (uint8_t)(16 * hi + lo);
        if (i < 5 && !take(c, ':')) return 0;
    }
    return 1;
}

enum sp_parse_result sp_parse_csv(const char *line, size_t len, sp_packet *out)
{
    const char prefix[] = "CSI_DATA,";
    if (!line || !out) return SP_PARSE_BAD;
    if (len < sizeof(prefix) - 1 || memcmp(line, prefix, sizeof(prefix) - 1))
        return SP_PARSE_OTHER;
    cursor c = {line + sizeof(prefix) - 1, line + len};
    sp_packet packet = {0};
    int64_t fields[24] = {0};
    for (size_t col = 1; col < 24; ++col) {
        if (col == 2) {
            if (!mac_address(&c, packet.mac)) return SP_PARSE_BAD;
        } else if (!number(&c, fields + col)) {
            return SP_PARSE_BAD;
        }
        if (!take(&c, ',')) return SP_PARSE_BAD;
    }
    if (fields[1] < 0 || fields[18] < 0 || fields[16] < 1 || fields[16] > 14 ||
        (fields[23] != 0 && fields[23] != 1)) return SP_PARSE_BAD;
    /* Parse the official row even if its PHY layout is outside the DSP
     * profile. The decoder separately verifies the physical bin map. */
    int64_t size = fields[22];
    if (size < 128 || size > 612 || size % 2) return SP_PARSE_BAD;
    if (fields[7] < 0 || fields[7] > 1 || fields[17] < 0 || fields[17] > 2 ||
        fields[5] < 0 || fields[5] > 3 || fields[11] < 0 || fields[11] > 3)
        return SP_PARSE_BAD;
    int quoted = take(&c, '"');
    if (!take(&c, '[')) return SP_PARSE_BAD;
    for (int i = 0; i < size; ++i) {
        int64_t v;
        if ((i && !take(&c, ',')) || !number(&c, &v) || v < INT16_MIN || v > INT16_MAX)
            return SP_PARSE_BAD;
        if (i < 128) packet.iq[i] = (int16_t)v;
    }
    if (!take(&c, ']') || (quoted && !take(&c, '"'))) return SP_PARSE_BAD;
    spaces(&c);
    (void)take(&c, '\r');
    (void)take(&c, '\n');
    if (c.at != c.end) return SP_PARSE_BAD;
    packet.sequence = (uint32_t)fields[1];
    packet.timestamp_us = (uint32_t)fields[18];
    packet.channel = (uint8_t)fields[16];
    packet.first_word_invalid = (uint8_t)fields[23];
    packet.bandwidth = (uint8_t)fields[7];
    packet.secondary_channel = (uint8_t)fields[17];
    packet.sig_mode = (uint8_t)fields[5];
    packet.stbc = (uint8_t)fields[11];
    packet.payload_length = (uint16_t)size;
    *out = packet;
    return SP_PARSE_OK;
}

int sp_profile_supported(const sp_packet *p)
{
    if (!p || p->bandwidth || p->secondary_channel || p->sig_mode > 1) return 0;
    return p->payload_length == 128 ||
           (p->sig_mode == 1 && (p->payload_length == 256 ||
                                (p->stbc && p->payload_length == 384)));
}

int sp_lltf_bin(const sp_packet *p, int k, float *real, float *imag)
{
    if (!sp_profile_supported(p) || !real || !imag || k == 0 || k < -26 || k > 26) return 0;
    int slot = k >= 0 ? k : 64 + k;
    if (slot < 2 && p->first_word_invalid) return 0;
    *imag = p->iq[2 * slot];
    *real = p->iq[2 * slot + 1];
    return 1;
}

int sp_packet_frame(const sp_packet *p, sp_complex frame[SP_TONES])
{
    if (!sp_profile_supported(p) || !frame) return 0;
    for (int i = 0; i < SP_TONES; ++i) {
        int k = i < 26 ? i - 26 : i - 25;
        int slot = k >= 0 ? k : 64 + k;
        if (slot < 2 && p->first_word_invalid) frame[i] = (sp_complex){0};
        else frame[i] = (sp_complex){p->iq[2 * slot + 1], p->iq[2 * slot]};
    }
    return 1;
}
