#ifndef SP_FIRMWARE_H
#define SP_FIRMWARE_H
#include "esp_csi.h"
#include "shiftproof.h"

/* Include model_4100.h for the frozen synthetic demonstration model.
 * The caller owns this state; use a single worker task for each stream. */
typedef struct {
    sp_window window;
    sp_session session;
    sp_packet packet;
    sp_complex frame[SP_TONES];
    double features[SP_FEATURES];
    uint8_t mac[6], channel, has_time;
    uint32_t last_us;
} sp_firmware;

/* The demo admits a 250 ms packet interval with 25 ms of jitter. Earlier
 * duplicate/extra packets are ignored. Gaps discard the partial window. */
int sp_firmware_init(sp_firmware *fw, const sp_model *model,
                     const uint8_t mac[6], unsigned channel);
int sp_firmware_packet(sp_firmware *fw, const sp_packet *packet);

#ifdef ESP_PLATFORM
#include "esp_wifi.h"
#include <string.h>
#if !CONFIG_IDF_TARGET_ESP32S3
#error This Wi-Fi CSI field layout is for ESP32-S3.
#endif
/* Receiver setup must enable LLTF and arrange one transmitter at 4 Hz.
 * Copy into caller-owned storage before returning from the Wi-Fi callback.
 * Pass the copy through a bounded queue to the worker, never the driver pointer. */
static inline int sp_from_idf(const wifi_csi_info_t *info, uint32_t sequence,
                              sp_packet *packet)
{
    if (!info || !info->buf || !packet || info->len < 128) return 0;
    packet->payload_length = info->len;
    packet->bandwidth = info->rx_ctrl.cwb;
    packet->secondary_channel = info->rx_ctrl.secondary_channel;
    packet->sig_mode = info->rx_ctrl.sig_mode;
    packet->stbc = info->rx_ctrl.stbc;
    if (!sp_profile_supported(packet)) return 0;
    packet->sequence = sequence;
    packet->timestamp_us = info->rx_ctrl.timestamp;
    packet->channel = info->rx_ctrl.channel;
    packet->first_word_invalid = info->first_word_invalid;
    memcpy(packet->mac, info->mac, sizeof(packet->mac));
    for (size_t i = 0; i < 128; ++i) packet->iq[i] = info->buf[i];
    return 1;
}
#endif
#endif
