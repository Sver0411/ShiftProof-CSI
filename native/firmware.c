#include "firmware.h"
#include <string.h>

int sp_firmware_init(sp_firmware *fw, const sp_model *model,
                     const uint8_t mac[6], unsigned channel)
{
    if (!fw || !mac || channel < 1 || channel > 14) return 0;
    if (!sp_session_init(&fw->session, model)) return 0;
    sp_window_reset(&fw->window);
    fw->has_time = 0;
    fw->channel = (uint8_t)channel;
    memcpy(fw->mac, mac, sizeof(fw->mac));
    return 1;
}

int sp_firmware_packet(sp_firmware *fw, const sp_packet *packet)
{
    if (!fw || !packet || packet->channel != fw->channel ||
        memcmp(packet->mac, fw->mac, sizeof(fw->mac)) ||
        !sp_profile_supported(packet)) return -1;
    if (fw->has_time) {
        /* Unsigned subtraction also handles the 32-bit timestamp wrap.
         * Differences above half the clock range indicate a stale packet. */
        uint32_t delta = packet->timestamp_us - fw->last_us;
        if (delta < UINT32_C(225000) || delta > UINT32_MAX / 2) return -1;
        if (delta > UINT32_C(275000)) sp_window_reset(&fw->window);
    }
    fw->last_us = packet->timestamp_us;
    fw->has_time = 1;
    if (!sp_packet_frame(packet, fw->frame)) return -1;
    return sp_push(&fw->window, fw->frame, fw->features);
}
