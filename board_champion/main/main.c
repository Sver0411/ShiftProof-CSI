#include "dsp.h"
#include "policy.h"
#include "serial.h"
#include "arithmetic.h"
#include "final_receiver.h"
#include "champion_model.h"
#include "driver/uart.h"
#include "esp_event.h"
#include "esp_heap_caps.h"
#include "esp_random.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "hal/uart_ll.h"
#include "soc/uart_struct.h"

#include <stdatomic.h>

_Static_assert((int)BF_DIM == (int)BF_FEATURES, "feature/model shape");

enum { FRAME_BYTES=48, TX_FRAMES=8, RX_SLICE=24, CATCH_UP=4 };
enum { START=1, DECISION, SLOT, QUERY, RECEIPT, HEALTH, AUDIT_SEED };
#define TONE_MASK ((UINT64_C(1)<<52)-1)

static struct {
    bf_mailbox box;
    sp_window dsp;
    sp_policy policies[2];
    sp_serial serial;
    float features[BF_FEATURES];
    uint64_t boot;
    uint32_t drops;
    uint8_t current, prior, tx_head, tx_count;
    uint8_t tx[TX_FRAMES][FRAME_BYTES];
} receiver;
static portMUX_TYPE guard=portMUX_INITIALIZER_UNLOCKED;
static _Atomic(uintptr_t) worker_owner, callback_owner;
static _Atomic(unsigned) worker_allocations, callback_allocations;

void esp_heap_trace_alloc_hook(void *ptr, size_t bytes, uint32_t caps)
{
    (void)bytes;
    (void)caps;
    uintptr_t worker=atomic_load_explicit(&worker_owner,memory_order_relaxed);
    uintptr_t callback=atomic_load_explicit(&callback_owner,memory_order_relaxed);
    if (!ptr || (!worker && !callback) || xPortInIsrContext()) return;
    uintptr_t current=(uintptr_t)xTaskGetCurrentTaskHandle();
    if (worker==current) atomic_fetch_add_explicit(&worker_allocations,1,memory_order_relaxed);
    if (callback==current) atomic_fetch_add_explicit(&callback_allocations,1,memory_order_relaxed);
}

static uint64_t time_us(void) { return (uint64_t)esp_timer_get_time(); }
static sp_policy *current(void) { return &receiver.policies[receiver.current]; }

static void put32(uint8_t *p, uint32_t value)
{
    for (unsigned i=0;i<4;++i) p[i]=(uint8_t)(value>>(8*i));
}

static void put64(uint8_t *p, uint64_t value)
{
    put32(p,(uint32_t)value);
    put32(p+4,(uint32_t)(value>>32));
}

/* UART1 is exclusively owned by this worker. A bounded ring absorbs the
 * audit/epoch burst. Optional telemetry yields four slots to control frames. */
static void emit(unsigned kind, unsigned detail, uint32_t epoch, uint32_t id, uint64_t stamp,
                 uint64_t slot, uint32_t a, uint32_t b, uint32_t c)
{
    unsigned limit=(kind==SLOT || kind==HEALTH) ? TX_FRAMES-4 : TX_FRAMES;
    if (receiver.tx_count>=limit) {
        ++receiver.drops;
        return;
    }
    unsigned index=(receiver.tx_head+receiver.tx_count)%TX_FRAMES;
    uint8_t *frame=receiver.tx[index];
    frame[0]='S'; frame[1]='P';
    frame[2]=(uint8_t)kind; frame[3]=(uint8_t)detail;
    put64(frame+4,receiver.boot);
    put32(frame+12,epoch);
    put32(frame+16,id);
    put64(frame+20,stamp);
    put64(frame+28,slot);
    put32(frame+36,a);
    put32(frame+40,b);
    put32(frame+44,c);
    ++receiver.tx_count;
}

static void flush_telemetry(void)
{
    while (receiver.tx_count && uart_ll_get_txfifo_len(&UART1)>=FRAME_BYTES) {
        uart_ll_write_txfifo(&UART1,receiver.tx[receiver.tx_head],FRAME_BYTES);
        receiver.tx_head=(receiver.tx_head+1)%TX_FRAMES;
        --receiver.tx_count;
    }
}

static void on_csi(void *context, wifi_csi_info_t *info)
{
    (void)context;
    if (!info || !info->buf) return;
    bf_packet p={.length=info->len,.channel=info->rx_ctrl.channel,
        .secondary=info->rx_ctrl.secondary_channel,.bandwidth=info->rx_ctrl.cwb,
        .sig_mode=info->rx_ctrl.sig_mode,.rx_state=info->rx_ctrl.rx_state,
        .first_invalid=info->first_word_invalid,.timestamp=info->rx_ctrl.timestamp};
    memcpy(p.mac,info->mac,sizeof p.mac);
    if (bf_supported(&p)) memcpy(p.iq,info->buf,sizeof p.iq);
    atomic_store_explicit(&callback_owner,(uintptr_t)xTaskGetCurrentTaskHandle(),memory_order_relaxed);
    portENTER_CRITICAL(&guard);
    /* Lock acquisition is the application ingress timestamp. An arrival that
     * reaches the lock after the boundary belongs to the next slot. */
    bf_offer(&receiver.box,&p,time_us());
    portEXIT_CRITICAL(&guard);
    atomic_store_explicit(&callback_owner,0,memory_order_relaxed);
}

static void issue(const bf_ticket *ticket, uint64_t slot)
{
    emit(QUERY,ticket->kind,ticket->epoch,ticket->id,time_us(),slot,
         ticket->window,sp_bits(ticket->probability),0);
}

static void next_epoch(uint64_t slot)
{
    sp_policy *p=current();
    uint32_t epoch=sp_next_epoch(p->epoch);
    if (p->epoch) {
        emit(AUDIT_SEED,0,p->epoch,0,time_us(),slot,p->audit_rng,p->spent,receiver.drops);
        bf_ticket ticket;
        while (sp_audit(p,&ticket)) issue(&ticket,slot);
        receiver.prior=1;
        receiver.current^=1;
    }
    sp_reset(&receiver.dsp);
    uint32_t active=esp_random(), audit;
    do { audit=esp_random(); } while (!audit);
    sp_policy_init(current(),CONFIG_SP_QUERY_CAP,active,audit,epoch);
    emit(START,CONFIG_SP_QUERY_CAP,epoch,0,time_us(),slot,current()->active_rng,0,receiver.drops);
}

static uint64_t next_deadline(void)
{
    return receiver.box.origin+(receiver.box.next_slot+1)*BF_SLOT_US;
}

static void poll_replies(void)
{
    for (unsigned j=0;j<RX_SLICE && time_us()<next_deadline() && uart_ll_get_rxfifo_len(&UART1);++j) {
        uint8_t byte;
        uart_ll_read_rxfifo(&UART1,&byte,1);
        sp_message m;
        if (!sp_serial_byte(&receiver.serial,byte,&m)) continue;
        /* Lines crossing a deadline require resubmission. Never apply a
         * UART backlog to an already closed report during catch-up. */
        if (time_us()>=next_deadline()) continue;
        sp_policy *p=current();
        sp_policy *previous=&receiver.policies[receiver.current^1];
        sp_receipt status=SP_BAD_REPLY;
        if (m.boot==receiver.boot && m.epoch==p->epoch)
            status=sp_reply(p,m.id,m.label,m.adjudicated,p->windows,0);
        else if (m.boot==receiver.boot && receiver.prior && m.epoch==previous->epoch)
            status=sp_reply(previous,m.id,m.label,m.adjudicated,BF_HORIZON+p->windows,1);
        emit(RECEIPT,status,m.epoch,m.id,time_us(),receiver.box.next_slot,
             (uint32_t)m.label,(uint32_t)m.adjudicated,0);
    }
}

static void close_slot(void)
{
    bf_packet p;
    uint64_t slot=receiver.box.next_slot, deadline=next_deadline(), start=time_us();
    portENTER_CRITICAL(&guard);
    int present=bf_take(&receiver.box,&p);
    portEXIT_CRITICAL(&guard);
    atomic_store_explicit(&worker_owner,(uintptr_t)xTaskGetCurrentTaskHandle(),memory_order_relaxed);
    uint64_t mask=TONE_MASK;
    if (present && p.first_invalid) mask^=UINT64_C(1)<<26;
    int finish=sp_push(&receiver.dsp,present ? p.iq : NULL,mask,receiver.features);
    sp_policy *s=current();
    if (finish==1) {
        sp_result row;
        unsigned w=s->windows;
        int ok=sp_step(s,&bf_source_model,&sp_source_calibration,receiver.features,&row);
        uint64_t decided=time_us();
        atomic_store_explicit(&worker_owner,0,memory_order_relaxed);
        if (ok) {
            const bf_decision *d=&row.decision;
            emit(DECISION,row.reasons,s->epoch,w,decided,deadline,(uint32_t)d->public_label,
                 sp_bits(d->fall_score),(uint32_t)(decided-start));
            if (d->ticket.id) issue(&d->ticket,slot);
            /* Stop trying optional telemetry when the FIFO needs time to drain. */
            if (!(w & 7)) emit(HEALTH,0,s->epoch,w,time_us(),slot,receiver.drops,
                (uint32_t)uxTaskGetStackHighWaterMark(NULL),(uint32_t)heap_caps_get_minimum_free_size(MALLOC_CAP_8BIT));
            if (s->windows==BF_HORIZON) next_epoch(slot);
        }
    } else {
        atomic_store_explicit(&worker_owner,0,memory_order_relaxed);
        emit(SLOT,(unsigned)present,s->epoch,0,time_us(),slot,present ? p.timestamp : 0,
             (uint32_t)(start-deadline),receiver.drops);
    }
}

static int hex(char c)
{
    if (c>='0' && c<='9') return c-'0';
    if (c>='a' && c<='f') return c-'a'+10;
    if (c>='A' && c<='F') return c-'A'+10;
    return -1;
}

static int mac_address(const char *str, uint8_t out[6])
{
    if (strlen(str)!=17) return 0;
    for (unsigned i=0;i<6;++i) {
        int a=hex(str[3*i]),b=hex(str[3*i+1]);
        if (a<0 || b<0 || (i<5 && str[3*i+2]!=':')) return 0;
        out[i]=(uint8_t)(16*a+b);
    }
    return 1;
}

void app_main(void)
{
    uint8_t mac[6];
    if (!mac_address(CONFIG_SP_SOURCE_MAC,mac)) return;
    const uart_config_t cfg_uart={.baud_rate=115200,.data_bits=UART_DATA_8_BITS,
        .parity=UART_PARITY_DISABLE,.stop_bits=UART_STOP_BITS_1,.flow_ctrl=UART_HW_FLOWCTRL_DISABLE,
        .source_clk=UART_SCLK_APB};
    ESP_ERROR_CHECK(uart_param_config(UART_NUM_1,&cfg_uart));
    ESP_ERROR_CHECK(uart_set_pin(UART_NUM_1,CONFIG_SP_UART_TX,CONFIG_SP_UART_RX,
                                UART_PIN_NO_CHANGE,UART_PIN_NO_CHANGE));
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    wifi_init_config_t cfg=WIFI_INIT_CONFIG_DEFAULT();
    cfg.nvs_enable=0;
    ESP_ERROR_CHECK(esp_wifi_init(&cfg));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_start());
    ESP_ERROR_CHECK(esp_wifi_set_ps(WIFI_PS_NONE));
    ESP_ERROR_CHECK(esp_wifi_set_bandwidth(WIFI_IF_STA,WIFI_BW_HT20));
    ESP_ERROR_CHECK(esp_wifi_set_channel(CONFIG_SP_CHANNEL,WIFI_SECOND_CHAN_NONE));
    wifi_promiscuous_filter_t filter={.filter_mask=WIFI_PROMIS_FILTER_MASK_DATA};
    ESP_ERROR_CHECK(esp_wifi_set_promiscuous_filter(&filter));
    ESP_ERROR_CHECK(esp_wifi_set_promiscuous(true));
    wifi_csi_config_t csi={.lltf_en=true};
    ESP_ERROR_CHECK(esp_wifi_set_csi_config(&csi));
    do { receiver.boot=((uint64_t)esp_random()<<32)|esp_random(); } while (!receiver.boot);
    next_epoch(0);
    bf_mailbox_init(&receiver.box,mac,CONFIG_SP_CHANNEL,time_us());
    ESP_ERROR_CHECK(esp_wifi_set_csi_rx_cb(on_csi,NULL));
    ESP_ERROR_CHECK(esp_wifi_set_csi(true));
    for (;;) {
        unsigned i=0;
        while (i<CATCH_UP && next_deadline()<=time_us()) { close_slot(); ++i; }
        flush_telemetry();
        if (i==CATCH_UP) taskYIELD();
        else { poll_replies(); vTaskDelay(1); }
    }
}
