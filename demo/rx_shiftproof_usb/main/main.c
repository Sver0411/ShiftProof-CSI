#include "dsp.h"
#include "policy.h"
#include "serial.h"
#include "arithmetic.h"
#include "final_receiver.h"
#include "champion_model.h"

#include "esp_event.h"
#include "esp_heap_caps.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "nvs_flash.h"

#include <stdatomic.h>
#include <stdio.h>
#include <string.h>

#define SP_CHANNEL 6
#define SP_QUERY_CAP 0
#define TONE_MASK ((UINT64_C(1) << 52) - 1)

static const uint8_t SRC_MAC[6] = {0x02, 0x00, 0x00, 0x00, 0x00, 0x01};

static struct {
    bf_mailbox box;
    sp_window dsp;
    sp_policy policy;
    float features[BF_FEATURES];
    int8_t last_rssi;
    uint32_t raw_mac_hits;
    uint16_t last_rej_len;
    uint8_t last_rej_sig, last_rej_bw, last_rej_sec, last_rej_state, last_rej_ch;
} rx;

static portMUX_TYPE guard = portMUX_INITIALIZER_UNLOCKED;
static _Atomic(uintptr_t) worker_owner, callback_owner;
static _Atomic(unsigned) worker_allocations, callback_allocations;

void esp_heap_trace_alloc_hook(void *ptr, size_t bytes, uint32_t caps)
{
    (void)bytes;
    (void)caps;
    uintptr_t worker = atomic_load_explicit(&worker_owner, memory_order_relaxed);
    uintptr_t callback = atomic_load_explicit(&callback_owner, memory_order_relaxed);
    if (!ptr || (!worker && !callback) || xPortInIsrContext()) return;
    uintptr_t cur = (uintptr_t)xTaskGetCurrentTaskHandle();
    if (worker == cur) atomic_fetch_add_explicit(&worker_allocations, 1, memory_order_relaxed);
    if (callback == cur) atomic_fetch_add_explicit(&callback_allocations, 1, memory_order_relaxed);
}

static uint64_t time_us(void) { return (uint64_t)esp_timer_get_time(); }

static void on_csi(void *context, wifi_csi_info_t *info)
{
    (void)context;
    if (!info || !info->buf) return;
    if (memcmp(info->mac, SRC_MAC, 6) != 0) return;

    bf_packet p = {
        .length = (uint16_t)info->len,
        .channel = (uint8_t)info->rx_ctrl.channel,
        .secondary = (uint8_t)info->rx_ctrl.secondary_channel,
        .bandwidth = (uint8_t)info->rx_ctrl.cwb,
        .sig_mode = (uint8_t)info->rx_ctrl.sig_mode,
        .rx_state = (uint8_t)info->rx_ctrl.rx_state,
        .first_invalid = (uint8_t)info->first_word_invalid,
        .timestamp = info->rx_ctrl.timestamp,
    };
    memcpy(p.mac, info->mac, 6);
    int sup = bf_supported(&p);
    if (sup) memcpy(p.iq, info->buf, sizeof(p.iq));

    atomic_store_explicit(&callback_owner, (uintptr_t)xTaskGetCurrentTaskHandle(), memory_order_relaxed);
    portENTER_CRITICAL(&guard);
    rx.raw_mac_hits++;
    rx.last_rssi = info->rx_ctrl.rssi;
    if (!sup) {
        rx.last_rej_len = p.length;
        rx.last_rej_sig = p.sig_mode;
        rx.last_rej_bw = p.bandwidth;
        rx.last_rej_sec = p.secondary;
        rx.last_rej_state = p.rx_state;
        rx.last_rej_ch = p.channel;
    }
    bf_offer(&rx.box, &p, time_us());
    portEXIT_CRITICAL(&guard);
    atomic_store_explicit(&callback_owner, 0, memory_order_relaxed);
}

static uint64_t next_deadline(void)
{
    return rx.box.origin + (rx.box.next_slot + 1) * BF_SLOT_US;
}

static void start_epoch(uint32_t epoch)
{
    sp_reset(&rx.dsp);
    uint32_t active = esp_random(), audit;
    do { audit = esp_random(); } while (!audit);
    sp_policy_init(&rx.policy, SP_QUERY_CAP, active, audit, epoch);
}

static void close_slot(void)
{
    bf_packet p;
    uint64_t slot = rx.box.next_slot;
    uint64_t t0 = time_us();
    int8_t rssi;
    uint32_t acc, gaps, filt, raw_hits;
    uint16_t rlen;
    uint8_t rsig, rbw, rsec, rstate, rch;

    portENTER_CRITICAL(&guard);
    int present = bf_take(&rx.box, &p);
    rssi = rx.last_rssi;
    acc = rx.box.accepted;
    gaps = rx.box.gaps;
    filt = rx.box.filtered;
    raw_hits = rx.raw_mac_hits;
    rlen = rx.last_rej_len;
    rsig = rx.last_rej_sig;
    rbw = rx.last_rej_bw;
    rsec = rx.last_rej_sec;
    rstate = rx.last_rej_state;
    rch = rx.last_rej_ch;
    portEXIT_CRITICAL(&guard);

    atomic_store_explicit(&worker_owner, (uintptr_t)xTaskGetCurrentTaskHandle(), memory_order_relaxed);
    uint64_t mask = TONE_MASK;
    if (present && p.first_invalid) mask ^= UINT64_C(1) << 26;
    int finish = sp_push(&rx.dsp, present ? p.iq : NULL, mask, rx.features);
    uint64_t t_dsp = time_us();

    unsigned idx = rx.dsp.count ? (unsigned)(rx.dsp.count - 1) : (unsigned)(BF_SLOTS - 1);
    float inc = rx.dsp.inc[idx];
    float tilt0 = rx.dsp.base[idx][4];
    float tilt1 = rx.dsp.base[idx][5];
    unsigned valid = rx.dsp.valid[idx];

    if (finish == 1) {
        sp_result row;
        unsigned w = rx.policy.windows;
        int ok = sp_step(&rx.policy, &bf_source_model, &sp_source_calibration, rx.features, &row);
        uint64_t t_dec = time_us();
        atomic_store_explicit(&worker_owner, 0, memory_order_relaxed);

        if (ok) {
            const bf_decision *d = &row.decision;
            unsigned walloc = atomic_load_explicit(&worker_allocations, memory_order_relaxed);
            unsigned calloc_cnt = atomic_load_explicit(&callback_allocations, memory_order_relaxed);
            uint32_t free_heap = (uint32_t)heap_caps_get_minimum_free_size(MALLOC_CAP_8BIT);
            printf("SP_DEC,%lu,%u,%d,%u,%.5f,%.5f,%.5f,%.5f,%.5f,%u,%lu,%u,%u,%lu\n",
                   (unsigned long)rx.policy.epoch, w, (int)d->public_label, (unsigned)row.proposed,
                   (double)d->fall_score, (double)row.routine_score,
                   (double)rx.features[32], (double)rx.features[33], (double)rx.features[18],
                   (unsigned)row.reasons, (unsigned long)(t_dec - t0),
                   walloc, calloc_cnt, (unsigned long)free_heap);
            printf("SP_FEAT,%lu,%u", (unsigned long)rx.policy.epoch, w);
            for (unsigned f = 0; f < BF_FEATURES; ++f) {
                printf(",%.6f", (double)rx.features[f]);
            }
            printf("\n");
            fflush(stdout);
            if (rx.policy.windows == BF_HORIZON) {
                start_epoch(sp_next_epoch(rx.policy.epoch));
            }
        }
    } else {
        atomic_store_explicit(&worker_owner, 0, memory_order_relaxed);
        printf("SP_SLOT,%llu,%d,%d,%u,%.6f,%.4f,%.4f,%lu,%lu,%lu,%lu,%lu\n",
               (unsigned long long)slot, present, (int)rssi, valid,
               (double)inc, (double)tilt0, (double)tilt1,
               (unsigned long)acc, (unsigned long)gaps, (unsigned long)filt,
               (unsigned long)(t_dsp - t0), (unsigned long)raw_hits);
        if (!present && filt > 0 && (slot % 8 == 0)) {
            printf("SP_DIAG,rej_len=%u,sig=%u,bw=%u,sec=%u,state=%u,ch=%u\n",
                   rlen, rsig, rbw, rsec, rstate, rch);
        }
        fflush(stdout);
    }
}

void app_main(void)
{
    esp_err_t ret = nvs_flash_init();
    if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ESP_ERROR_CHECK(nvs_flash_init());
    }
    ESP_ERROR_CHECK(esp_event_loop_create_default());

    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    cfg.nvs_enable = 0;
    ESP_ERROR_CHECK(esp_wifi_init(&cfg));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_start());
    ESP_ERROR_CHECK(esp_wifi_set_ps(WIFI_PS_NONE));
    ESP_ERROR_CHECK(esp_wifi_set_bandwidth(WIFI_IF_STA, WIFI_BW_HT20));
    ESP_ERROR_CHECK(esp_wifi_set_channel(SP_CHANNEL, WIFI_SECOND_CHAN_NONE));

    wifi_promiscuous_filter_t filter = {.filter_mask = WIFI_PROMIS_FILTER_MASK_ALL};
    ESP_ERROR_CHECK(esp_wifi_set_promiscuous_filter(&filter));
    ESP_ERROR_CHECK(esp_wifi_set_promiscuous(true));

    wifi_csi_config_t csi = {
        .lltf_en = true,
        .htltf_en = false,
        .stbc_htltf2_en = false,
        .ltf_merge_en = true,
        .channel_filter_en = true,
        .manu_scale = false,
        .shift = false,
    };
    ESP_ERROR_CHECK(esp_wifi_set_csi_config(&csi));

    start_epoch(1);
    bf_mailbox_init(&rx.box, SRC_MAC, SP_CHANNEL, time_us());
    ESP_ERROR_CHECK(esp_wifi_set_csi_rx_cb(on_csi, NULL));
    ESP_ERROR_CHECK(esp_wifi_set_csi(true));

    printf("SP_RX_READY mac=02:00:00:00:00:01 ch=%d bw=HT20 kernel=ShiftProof-CSI-C11\n", SP_CHANNEL);
    fflush(stdout);

    for (;;) {
        unsigned i = 0;
        while (i < 4 && next_deadline() <= time_us()) {
            close_slot();
            ++i;
        }
        vTaskDelay(1);
    }
}
