#include "final_receiver.h"
#include <string.h>

int bf_supported(const bf_packet *p)
{
    /* Radio configured for LLTF only. No inference from length alone. */
    return p && p->length == BF_WIRE_BYTES && p->sig_mode <= 1 &&
           !p->bandwidth && !p->secondary && !p->rx_state && p->first_invalid <= 1;
}

int bf_mailbox_init(bf_mailbox *b, const uint8_t mac[6], unsigned channel, uint64_t origin)
{
    if (!b || !mac || channel < 1 || channel > 14) return 0;
    memset(b, 0, sizeof(*b));
    b->channel = (uint8_t)channel;
    memcpy(b->mac, mac, sizeof(b->mac));
    b->origin = origin;
    return 1;
}

int bf_offer(bf_mailbox *b, const bf_packet *p, uint64_t arrival)
{
    if (!b || !p) return 0;
    if (!bf_supported(p) || p->channel != b->channel || memcmp(b->mac, p->mac, 6)) {
        ++b->filtered;
        return 0;
    }
    if (arrival < b->origin || (b->have_time && arrival < b->last_arrival)) {
        ++b->stale;
        return 0;
    }
    uint64_t slot = (arrival - b->origin) / BF_SLOT_US;
    uint32_t delta = p->timestamp - b->timestamp;
    if (slot < b->next_slot || (b->have_time && arrival - b->last_arrival < INT32_MAX &&
                                (!delta || delta > INT32_MAX))) {
        ++b->stale;
        return 0;
    }
    unsigned cell = (unsigned)(slot & 1u);
    if (b->occupied[cell]) {
        if (b->tag[cell] == slot) ++b->replaced;
        else ++b->evicted;
    }
    b->occupied[cell] = 1;
    b->tag[cell] = slot;
    b->packet[cell] = *p;
    b->timestamp = p->timestamp;
    b->last_arrival = arrival;
    b->have_time = 1;
    ++b->accepted;
    return 1;
}

int bf_take(bf_mailbox *b, bf_packet *p)
{
    uint64_t slot = b->next_slot++;
    unsigned cell = (unsigned)(slot & 1u);
    if (!b->occupied[cell] || b->tag[cell] != slot) {
        ++b->gaps;
        return 0;
    }
    b->occupied[cell] = 0;
    *p = b->packet[cell];
    return 1;
}

void bf_decode(const bf_packet *p, bf_iq frame[BF_TONES])
{
    for (int i = 0; i < BF_TONES; ++i) {
        int k = i < 26 ? i - 26 : i - 25;
        int bin = k < 0 ? 64 + k : k;
        if (bin == 1 && p->first_invalid) {
            frame[i] = (bf_iq){0};
        } else {
            frame[i] = (bf_iq){p->iq[2 * bin + 1], p->iq[2 * bin]};
        }
    }
}
