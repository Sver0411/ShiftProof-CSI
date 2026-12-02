#include "final_controller.h"
#include "final_model.h"
#include "final_receiver.h"
#include "esp_event.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "esp_random.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include <fcntl.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdatomic.h>
#include <string.h>
#include <unistd.h>

_Static_assert((int)BF_DIM == (int)BF_FEATURES, "feature/model shape");
#if !CONFIG_IDF_TARGET_ESP32S3
#error This receiver requires the ESP32-S3 CSI layout.
#endif

static struct {
    bf_mailbox box;
    bf_window window;
    bf_session session;
    bf_iq frame[BF_TONES];
    float features[BF_FEATURES];
    uint8_t mac[6];
    uint32_t epoch, seed, audit_seed;
    uint32_t callback_us[2];
    /* Preserve unpaid replies to the last epoch without duplicating a controller.
     * Ticket identities and window indices are frozen before rollover. */
    uint8_t archived_window[BF_LIMIT], archived_kind[BF_LIMIT], archived_count;
    uint32_t archived_epoch;
    uint64_t decisions;
    char command[64];
    unsigned command_len, discard_line;
} receiver;
static portMUX_TYPE guard = portMUX_INITIALIZER_UNLOCKED;

/* Heap hooks also see allocation inside libm. Filter by the marked task and
 * exclude interrupts; counters have one writer each. Never log inside a hook. */
static _Atomic(uintptr_t) traced_worker, traced_callback;
static _Atomic(unsigned) worker_allocs, callback_allocs;
void esp_heap_trace_alloc_hook(void *ptr, size_t size, uint32_t caps)
{
    (void)size;
    (void)caps;
    uintptr_t worker = atomic_load_explicit(&traced_worker, memory_order_relaxed);
    uintptr_t callback = atomic_load_explicit(&traced_callback, memory_order_relaxed);
    if (!ptr || (!worker && !callback) || xPortInIsrContext()) return;
    uintptr_t current = (uintptr_t)xTaskGetCurrentTaskHandle();
    if (current == worker) atomic_fetch_add_explicit(&worker_allocs, 1, memory_order_relaxed);
    if (current == callback) atomic_fetch_add_explicit(&callback_allocs, 1, memory_order_relaxed);
}

static void trace_worker(int enable)
{
    atomic_store(&traced_worker, enable ? (uintptr_t)xTaskGetCurrentTaskHandle() : 0);
}

#if CONFIG_BF_CAPTURE_ONE
static struct {
    wifi_pkt_rx_ctrl_t ctrl;
    bf_packet packet;
    uint8_t driver[BF_WIRE_BYTES];
    int ready;
} capture;

static void print_capture(void)
{
    /* Capture state is written once, in a bounded critical section. */
    portENTER_CRITICAL(&guard);
    int ready = capture.ready;
    if (ready == 1) capture.ready = 2;
    portEXIT_CRITICAL(&guard);
    if (ready != 1) return;
    const bf_packet *p = &capture.packet;
    const wifi_pkt_rx_ctrl_t *c = &capture.ctrl;
    printf("DRIVER_HEX,0,%" PRIu32 ",", p->timestamp);
    for (unsigned i = 0; i < p->length; ++i) printf("%02x", (unsigned)capture.driver[i]);
    printf("\nCSI_DATA,0,%02x:%02x:%02x:%02x:%02x:%02x,%d,%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%d,%u,%u,%u,%" PRIu32 ",%u,%u,%u,%u,%u,\"[",
           p->mac[0],p->mac[1],p->mac[2],p->mac[3],p->mac[4],p->mac[5],
           c->rssi,c->rate,c->sig_mode,c->mcs,c->cwb,c->smoothing,c->not_sounding,
           c->aggregation,c->stbc,c->fec_coding,c->sgi,c->noise_floor,c->ampdu_cnt,
           c->channel,c->secondary_channel,p->timestamp,c->ant,c->sig_len,c->rx_state,p->length,p->first_invalid);
    for (unsigned i = 0; i < p->length; ++i) printf("%s%d", i ? "," : "", p->iq[i]);
    puts("]\"");
}
#endif

static void on_csi(void *context, wifi_csi_info_t *info)
{
    (void)context;
    if (!info || !info->buf) return;
    int64_t entered = esp_timer_get_time();
    bf_packet p = {.length = info->len, .channel = info->rx_ctrl.channel,
        .secondary = info->rx_ctrl.secondary_channel, .bandwidth = info->rx_ctrl.cwb,
        .sig_mode = info->rx_ctrl.sig_mode, .rx_state = info->rx_ctrl.rx_state,
        .first_invalid = info->first_word_invalid, .timestamp = info->rx_ctrl.timestamp};
    memcpy(p.mac, info->mac, sizeof(p.mac));
    if (bf_supported(&p)) memcpy(p.iq, info->buf, sizeof(p.iq));
    uint64_t arrival = (uint64_t)entered;
    portENTER_CRITICAL(&guard);
    atomic_store(&traced_callback, (uintptr_t)xTaskGetCurrentTaskHandle());
    int accepted = bf_offer(&receiver.box, &p, arrival);
    atomic_store(&traced_callback, 0);
    if (accepted) {
        unsigned cell = (unsigned)(((arrival - receiver.box.origin) / BF_SLOT_US) & 1u);
        receiver.callback_us[cell] = (uint32_t)(esp_timer_get_time() - entered);
    }
#if CONFIG_BF_CAPTURE_ONE
    if (accepted && !capture.ready) {
        memcpy(capture.driver, info->buf, sizeof(capture.driver));
        capture.ctrl = info->rx_ctrl;
        capture.packet = p;
        capture.ready = 1;
    }
#else
    (void)accepted;
#endif
    portEXIT_CRITICAL(&guard);
}

static void request(const bf_ticket *t)
{
    printf("QUERY,%" PRIu32 ",%u,%u,%u,%.8g,%" PRId64 "\n",
           t->epoch,t->id,t->window,t->kind,(double)t->probability,esp_timer_get_time());
}

static void start_epoch(void)
{
    if (!++receiver.epoch) ++receiver.epoch;
    receiver.seed = esp_random();
    receiver.audit_seed = esp_random();
    trace_worker(1);
    bf_reset(&receiver.window);
    ESP_ERROR_CHECK(bf_init(&receiver.session, &bf_source_model, CONFIG_BF_QUERY_CAP,
                            receiver.seed, receiver.audit_seed, receiver.epoch) ? ESP_OK : ESP_FAIL);
    trace_worker(0);
    printf("EPOCH,%" PRIu32 ",%" PRIu32 ",%" PRIu32 "\n",receiver.epoch,receiver.seed,receiver.audit_seed);
}

static void archive(void)
{
    bf_session *s = &receiver.session;
    bf_ticket t;
    for (;;) {
        trace_worker(1);
        int issued = bf_audit(s, &t);
        trace_worker(0);
        if (!issued) break;
        request(&t);
    }
    receiver.archived_count = s->spent;
    receiver.archived_epoch = s->epoch;
    for (unsigned i = 0; i < s->spent; ++i) {
        receiver.archived_kind[i] = s->requests[i].answered ? 0 : s->requests[i].kind;
        receiver.archived_window[i] = s->requests[i].window;
    }
    start_epoch();
}

static void reply_line(void)
{
    unsigned id;
    int label, used = 0, ok = 0;
    uint32_t epoch;
    if (sscanf(receiver.command, "REPLY,%" SCNu32 ",%u,%d%n", &epoch, &id, &label, &used) != 3 ||
        receiver.command[used] || !id || label < -1 || label > 3) return;
    if (epoch == receiver.epoch) {
        trace_worker(1);
        ok = bf_reply(&receiver.session,epoch,id,label);
        trace_worker(0);
    }
    else if (epoch == receiver.archived_epoch && id <= receiver.archived_count) {
        unsigned kind = receiver.archived_kind[id - 1];
        unsigned age = BF_HORIZON + receiver.session.windows - receiver.archived_window[id - 1];
        if ((kind == BF_AUDIT && receiver.session.windows >= BF_DELAY) ||
            (kind == BF_ACTIVE && age >= BF_DELAY)) {
            receiver.archived_kind[id - 1] = 0;
            ok = 1;
        }
    }
    printf("RECEIPT,%" PRIu32 ",%u,%d,%d,%" PRId64 "\n",epoch,id,label,ok,esp_timer_get_time());
}

static void poll_replies(void)
{
    char data[64];
    ssize_t n = read(STDIN_FILENO, data, sizeof(data));
    for (ssize_t i = 0; i < n; ++i) {
        if (data[i] == '\r') continue;
        if (data[i] == '\n') {
            receiver.command[receiver.command_len] = 0;
            if (!receiver.discard_line) reply_line();
            receiver.command_len = receiver.discard_line = 0;
        } else if (receiver.command_len + 1 < sizeof(receiver.command)) {
            receiver.command[receiver.command_len++] = data[i];
        } else {
            receiver.discard_line = 1;
        }
    }
}

static void close_slot(void)
{
    bf_packet p;
    uint64_t slot = receiver.box.next_slot;
    int64_t start = esp_timer_get_time();
    portENTER_CRITICAL(&guard);
    int present = bf_take(&receiver.box, &p);
    uint32_t callback_us = present ? receiver.callback_us[slot & 1u] : 0;
    portEXIT_CRITICAL(&guard);
    trace_worker(1);
    if (present) bf_decode(&p, receiver.frame);
    int finish = bf_push(&receiver.window,present ? receiver.frame : NULL,receiver.features);
    trace_worker(0);
    int64_t processed = esp_timer_get_time();
    if (finish == 1) {
        bf_decision d;
        unsigned window = receiver.session.windows;
        trace_worker(1);
        ESP_ERROR_CHECK(bf_step(&receiver.session,&bf_source_model,receiver.features,&d) ? ESP_OK : ESP_FAIL);
        trace_worker(0);
        int64_t decided = esp_timer_get_time();
        printf("DECISION,%" PRIu32 ",%u,%d,%d,%" PRIu64 ",%" PRId64 ",%" PRId64 "\n",
               receiver.epoch,window,d.raw,d.public_label,receiver.box.origin+(slot+1)*BF_SLOT_US,decided,decided-start);
        ++receiver.decisions;
        if (d.ticket.id) request(&d.ticket);
        if (receiver.session.windows == BF_HORIZON) archive();
        uint32_t accepted,replaced,evicted,gaps,filtered,stale;
        portENTER_CRITICAL(&guard);
        accepted=receiver.box.accepted; replaced=receiver.box.replaced; evicted=receiver.box.evicted;
        gaps=receiver.box.gaps; filtered=receiver.box.filtered; stale=receiver.box.stale;
        portEXIT_CRITICAL(&guard);
        printf("HEALTH,%" PRIu64 ",%" PRIu32 ",%" PRIu32 ",%" PRIu32 ",%" PRIu32 ",%" PRIu32 ",%" PRIu32 ",%u,%u,%u,%u\n",
               receiver.decisions,accepted,replaced,evicted,gaps,filtered,stale,
               (unsigned)uxTaskGetStackHighWaterMark(NULL),
               (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_8BIT),
               atomic_load(&worker_allocs),atomic_load(&callback_allocs));
    }
    printf("SLOT,%" PRIu64 ",%d,%" PRIu32 ",%" PRIu32 ",%" PRId64 "\n",
           slot,present,present ? p.timestamp : 0,callback_us,processed-start);
}

void app_main(void)
{
    unsigned m[6];
    if (sscanf(CONFIG_BF_SOURCE_MAC,"%2x:%2x:%2x:%2x:%2x:%2x",m,m+1,m+2,m+3,m+4,m+5) != 6) return;
    for (unsigned i=0;i<6;++i) receiver.mac[i]=(uint8_t)m[i];
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    cfg.nvs_enable = 0;
    ESP_ERROR_CHECK(esp_wifi_init(&cfg));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_start());
    ESP_ERROR_CHECK(esp_wifi_set_ps(WIFI_PS_NONE));
    ESP_ERROR_CHECK(esp_wifi_set_bandwidth(WIFI_IF_STA,WIFI_BW_HT20));
    ESP_ERROR_CHECK(esp_wifi_set_channel(CONFIG_BF_CHANNEL,WIFI_SECOND_CHAN_NONE));
    wifi_promiscuous_filter_t filter = {.filter_mask = WIFI_PROMIS_FILTER_MASK_DATA};
    ESP_ERROR_CHECK(esp_wifi_set_promiscuous_filter(&filter));
    ESP_ERROR_CHECK(esp_wifi_set_promiscuous(true));
    wifi_csi_config_t csi = {.lltf_en = true};
    ESP_ERROR_CHECK(esp_wifi_set_csi_config(&csi));
    start_epoch();
    uint64_t origin = esp_timer_get_time();
    ESP_ERROR_CHECK(bf_mailbox_init(&receiver.box,receiver.mac,CONFIG_BF_CHANNEL,origin) ? ESP_OK : ESP_FAIL);
    ESP_ERROR_CHECK(esp_wifi_set_csi_rx_cb(on_csi,NULL));
    ESP_ERROR_CHECK(esp_wifi_set_csi(true));
    int flags = fcntl(STDIN_FILENO,F_GETFL);
    if (flags >= 0) (void)fcntl(STDIN_FILENO,F_SETFL,flags | O_NONBLOCK);
    printf("START,%" PRIu64 ",%" PRIu32 ",%u\n",origin,receiver.seed,CONFIG_BF_QUERY_CAP);
    for (;;) {
        poll_replies();
        while (origin + (receiver.box.next_slot + 1) * BF_SLOT_US <= (uint64_t)esp_timer_get_time())
            close_slot();
#if CONFIG_BF_CAPTURE_ONE
        print_capture();
#endif
        vTaskDelay(1);
    }
}
