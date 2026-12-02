#include <stdio.h>
#include <string.h>
#include "esp_event.h"
#include "esp_mac.h"
#include "esp_now.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "nvs_flash.h"

#define SP_CHANNEL 6
#define SP_TX_PERIOD_MS 125 /* 8 Hz -> ~2 packets per 250 ms ShiftProof-CSI slot */

static const uint8_t TX_MAC[6] = {0x02, 0x00, 0x00, 0x00, 0x00, 0x01};
static const uint8_t BCAST_MAC[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};

typedef struct __attribute__((packed)) {
    char magic[4];
    uint32_t seq;
    uint64_t time_us;
} sp_beacon_t;

void app_main(void)
{
    esp_err_t ret = nvs_flash_init();
    if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ESP_ERROR_CHECK(nvs_flash_init());
    }
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());

    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&cfg));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_mac(WIFI_IF_STA, TX_MAC));
    ESP_ERROR_CHECK(esp_wifi_start());
    ESP_ERROR_CHECK(esp_wifi_set_ps(WIFI_PS_NONE));
    ESP_ERROR_CHECK(esp_wifi_set_protocol(WIFI_IF_STA, WIFI_PROTOCOL_11B | WIFI_PROTOCOL_11G | WIFI_PROTOCOL_11N));
    ESP_ERROR_CHECK(esp_wifi_set_bandwidth(WIFI_IF_STA, WIFI_BW_HT20));
    ESP_ERROR_CHECK(esp_wifi_set_channel(SP_CHANNEL, WIFI_SECOND_CHAN_NONE));
    ESP_ERROR_CHECK(esp_wifi_set_max_tx_power(78)); /* ~19.5 dBm stable indoor link */

    ESP_ERROR_CHECK(esp_now_init());
    esp_now_peer_info_t peer = {0};
    memcpy(peer.peer_addr, BCAST_MAC, 6);
    peer.channel = SP_CHANNEL;
    peer.ifidx = WIFI_IF_STA;
    peer.encrypt = false;
    ESP_ERROR_CHECK(esp_now_add_peer(&peer));

    esp_now_rate_config_t rate_cfg = {
        .phymode = WIFI_PHY_MODE_HT20,
        .rate = WIFI_PHY_RATE_MCS0_LGI,
        .ersu = false,
        .dcm = false,
    };
    ESP_ERROR_CHECK(esp_now_set_peer_rate_config(BCAST_MAC, &rate_cfg));

    printf("SP_TX_READY mac=02:00:00:00:00:01 ch=%d bw=HT20 rate=MCS0_LGI period_ms=%d\n",
           SP_CHANNEL, SP_TX_PERIOD_MS);
    fflush(stdout);

    sp_beacon_t pkt = {.magic = {'S', 'P', 'T', 'X'}, .seq = 0, .time_us = 0};
    uint32_t ok_cnt = 0, err_cnt = 0;

    for (;;) {
        pkt.seq++;
        pkt.time_us = (uint64_t)esp_timer_get_time();
        esp_err_t err = esp_now_send(BCAST_MAC, (const uint8_t *)&pkt, sizeof(pkt));
        if (err == ESP_OK) {
            ok_cnt++;
        } else {
            err_cnt++;
        }
        if ((pkt.seq % 40) == 0) {
            printf("SP_TX_HB seq=%lu ok=%lu err=%lu\n",
                   (unsigned long)pkt.seq, (unsigned long)ok_cnt, (unsigned long)err_cnt);
            fflush(stdout);
        }
        vTaskDelay(pdMS_TO_TICKS(SP_TX_PERIOD_MS));
    }
}
