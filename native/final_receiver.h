#ifndef BF_FINAL_RECEIVER_H
#define BF_FINAL_RECEIVER_H
#include "finalist_features.h"
#include <stdint.h>

enum { BF_SLOT_US = 250000, BF_WIRE_BYTES = 128 };
typedef struct {
    uint8_t mac[6], channel, secondary, bandwidth, sig_mode, rx_state, first_invalid;
    uint16_t length;
    uint32_t timestamp;
    int8_t iq[BF_WIRE_BYTES];
} bf_packet;

typedef struct {
    bf_packet packet[2];
    uint64_t tag[2], next_slot, last_arrival, origin;
    uint32_t timestamp, accepted, replaced, evicted, stale, gaps, filtered;
    uint8_t occupied[2], have_time, mac[6], channel;
} bf_mailbox;

/* Callers serialize offer/take. A slot is closed on its absolute deadline.
 * Two tagged cells allow a worker to read N after N+1 has arrived. */
int bf_mailbox_init(bf_mailbox *box, const uint8_t mac[6], unsigned channel, uint64_t origin_us);
int bf_offer(bf_mailbox *box, const bf_packet *packet, uint64_t arrival_us);
int bf_take(bf_mailbox *box, bf_packet *packet);
int bf_supported(const bf_packet *packet);
void bf_decode(const bf_packet *packet, bf_iq frame[BF_TONES]);
#endif
