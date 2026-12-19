/* ha-mqtt-button
 * main.c only wires hardware to the logic in core/; anything worth testing belongs in core/.
 * One 10 ms loop: LED status, BOOT button sampling, and temperature/discovery publishing. */
#include <stdbool.h>
#include <stdlib.h>

#include "app_core.h"
#include "button.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_netif.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "ha_mqtt.h"
#include "ha_timing.h"
#include "led.h"
#include "mqtt_link.h"
#include "nvs_flash.h"
#include "sdkconfig.h"
#include "tsens.h"
#include "wifi.h"

#define LOOP_MS 10
#define ANNOUNCE_RETRY_MS 1000u /* how soon a refused announce is tried again */

static const char *TAG = "ha-mqtt-button";

static ha_ids_t s_ids;
static char s_topic[HA_TOPIC_MAX];
static char s_payload[HA_PAYLOAD_MAX];

static uint32_t now_ms(void)
{
    return (uint32_t)(esp_timer_get_time() / 1000);
}

/* Builds a topic into s_topic; the sizes are proved by the PC tests, so failure is a programming error. */
static const char *topic(ha_topic_t kind)
{
    if (ha_topic(&s_ids, kind, s_topic, sizeof s_topic) < 0) abort();
    return s_topic;
}

/* Reads the die temperature and publishes it (retained). True if the client accepted it. */
static bool publish_temperature(void)
{
    float c;
    char text[16];
    esp_err_t err = tsens_read(&c);
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "temperature read failed: %s", esp_err_to_name(err));
        return false;
    }
    if (ha_format_temp(ha_round_deci(c), text, sizeof text) < 0) return false;
    bool ok = mqtt_link_publish(topic(HA_TOPIC_TEMP_STATE), text, true) >= 0;
    ESP_LOGI(TAG, "chip temperature %s C %s", text, ok ? "published" : "refused, will retry");
    return ok;
}

/* Discovery configs, then "online", all retained. True if every publish was accepted. */
static bool publish_announce(void)
{
    bool ok = true;
    if (ha_config_event(&s_ids, HA_SW_VERSION, s_payload, sizeof s_payload) < 0) abort();
    ok &= mqtt_link_publish(topic(HA_TOPIC_EVENT_CONFIG), s_payload, true) >= 0;
    if (ha_config_temperature(&s_ids, HA_SW_VERSION, s_payload, sizeof s_payload) < 0) abort();
    ok &= mqtt_link_publish(topic(HA_TOPIC_TEMP_CONFIG), s_payload, true) >= 0;
    ok &= mqtt_link_publish(topic(HA_TOPIC_AVAILABILITY), HA_AVAILABILITY_ONLINE, true) >= 0;
    ESP_LOGI(TAG, "discovery + online %s", ok ? "published" : "refused, will retry");
    return ok;
}

static void init_ids(void)
{
    uint8_t mac[6];
    ESP_ERROR_CHECK(esp_read_mac(mac, ESP_MAC_WIFI_STA));
    if (ha_ids_init(&s_ids, mac, CONFIG_HAMB_DISCOVERY_PREFIX) != 0) {
        ESP_LOGE(TAG, "discovery prefix \"%s\" is invalid (1-32 of A-Z a-z 0-9 _ -); using homeassistant",
                 CONFIG_HAMB_DISCOVERY_PREFIX);
        ESP_ERROR_CHECK(ha_ids_init(&s_ids, mac, "homeassistant") == 0 ? ESP_OK : ESP_FAIL);
    }
    ESP_LOGI(TAG, "node id %s, discovery prefix %s", s_ids.node_id, s_ids.prefix);
}

void app_main(void)
{
    ESP_LOGI(TAG, "starting, version %s", HA_SW_VERSION);
    esp_err_t err = nvs_flash_init(); /* Wi-Fi keeps calibration data in NVS */
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    ESP_ERROR_CHECK(err);
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    ESP_ERROR_CHECK(led_init());
    ESP_ERROR_CHECK(button_init());
    ESP_ERROR_CHECK(tsens_init());
    init_ids();

    if (wifi_start() == ESP_OK) ESP_ERROR_CHECK(mqtt_link_start(&s_ids));
    else ESP_LOGE(TAG, "Wi-Fi not started: the LED stays red");

    uint32_t t = now_ms(), last_announce_try = t - ANNOUNCE_RETRY_MS;
    btn_t btn;
    ha_period_t temp_period;
    btn_init(&btn, t, button_raw_pressed());
    ha_period_init(&temp_period, t);

    for (;;) {
        t = now_ms();
        bool wifi_up = wifi_is_up(), mqtt_up = mqtt_link_is_up();
        led_set(app_scale(app_link_colour(wifi_up, mqtt_up), app_heartbeat_level(t)));

        if (btn_update(&btn, t, button_raw_pressed())) {
            if (!mqtt_up) {
                ESP_LOGW(TAG, "BOOT pressed while MQTT is down: dropped");
            } else if (mqtt_link_publish(topic(HA_TOPIC_BUTTON_EVENT), HA_EVENT_PRESS_PAYLOAD, false) >= 0) {
                ESP_LOGI(TAG, "BOOT pressed: event published");
            } else {
                ESP_LOGW(TAG, "BOOT pressed: publish refused, dropped");
            }
        }

        if (mqtt_up && (uint32_t)(t - last_announce_try) >= ANNOUNCE_RETRY_MS && mqtt_link_take_announce()) {
            last_announce_try = t;
            if (!publish_announce()) mqtt_link_request_announce();
            if (publish_temperature()) ha_period_done(&temp_period, t);
        } else if (mqtt_up && ha_period_due(&temp_period, t)) {
            if (publish_temperature()) ha_period_done(&temp_period, t);
        }

        vTaskDelay(pdMS_TO_TICKS(LOOP_MS));
    }
}
