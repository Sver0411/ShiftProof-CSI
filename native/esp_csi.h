#ifndef ESP_CSI_H
#define ESP_CSI_H
#include <stddef.h>
#include <stdint.h>
#include "shiftproof.h"

/* ESP32-S3, primary 20 MHz, no secondary channel, LLTF enabled.
 * iq is the 64-bin LLTF in wire order (imaginary, real). */
typedef struct {
    uint32_t sequence;
    uint32_t timestamp_us;
    uint8_t mac[6];
    uint8_t channel;
    uint8_t first_word_invalid;
    uint8_t bandwidth, secondary_channel, sig_mode, stbc;
    uint16_t payload_length;
    int16_t iq[128]; /* logger can multiply raw signed bytes by a gain */
} sp_packet;

enum sp_parse_result { SP_PARSE_OK, SP_PARSE_OTHER, SP_PARSE_BAD };

/* Bounded buffer, with optional trailing CR/LF. Never requires a NUL byte.
 * Returns SP_PARSE_OTHER for a serial log message or CSV header.
 * Writes the caller's packet only on success. */
enum sp_parse_result sp_parse_csv(const char *line, size_t len, sp_packet *out);

/* Fetch a physical LLTF carrier (-26..-1,1..26). Ignores DC, guard tones,
 * and flagged corrupt samples. 1 = success, 0 = unavailable. */
int sp_profile_supported(const sp_packet *p);
int sp_packet_frame(const sp_packet *p, sp_complex frame[SP_TONES]);
int sp_lltf_bin(const sp_packet *p, int k, float *real, float *imag);

#endif
