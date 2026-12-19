#include "mqtt_link.h"

#include <stdatomic.h>
#include <string.h>

#include "esp_log.h"
#include "mqtt_client.h"
#include "sdkconfig.h"

static const char *TAG = "mqtt";
static esp_mqtt_client_handle_t s_client;
static const ha_ids_t *s_ids;
static char s_avail_topic[HA_TOPIC_MAX], s_status_topic[HA_TOPIC_MAX];
static atomic_bool s_up, s_announce;

static void on_event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    (void)arg, (void)base;
    const esp_mqtt_event_handle_t e = data;
    switch ((esp_mqtt_event_id_t)id) {
    case MQTT_EVENT_CONNECTED:
        ESP_LOGI(TAG, "connected to %s", CONFIG_HAMB_BROKER_URI);
        atomic_store(&s_up, true);
        esp_mqtt_client_subscribe(e->client, s_status_topic, 1);
        atomic_store(&s_announce, true);
        break;
    case MQTT_EVENT_DISCONNECTED:
        if (atomic_exchange(&s_up, false)) ESP_LOGW(TAG, "disconnected, the client retries on its own");
        break;
    case MQTT_EVENT_DATA:
        if (ha_is_ha_online(s_ids, e->topic, e->topic_len, e->data, e->data_len)) {
            ESP_LOGI(TAG, "Home Assistant came online: announcing again");
            atomic_store(&s_announce, true);
        }
        break;
    case MQTT_EVENT_ERROR:
        if (e->error_handle->error_type == MQTT_ERROR_TYPE_CONNECTION_REFUSED)
            ESP_LOGE(TAG, "broker refused the connection (code 0x%x): check username/password",
                     e->error_handle->connect_return_code);
        else
            ESP_LOGW(TAG, "error type %d", e->error_handle->error_type);
        break;
    default:
        break;
    }
}

esp_err_t mqtt_link_start(const ha_ids_t *ids)
{
    s_ids = ids;
    if (ha_topic(ids, HA_TOPIC_AVAILABILITY, s_avail_topic, sizeof s_avail_topic) < 0 ||
        ha_topic(ids, HA_TOPIC_HA_STATUS, s_status_topic, sizeof s_status_topic) < 0)
        return ESP_ERR_INVALID_SIZE;

    esp_mqtt_client_config_t cfg = {
        .broker.address.uri = CONFIG_HAMB_BROKER_URI,
        .credentials.client_id = ids->node_id,
        .session.last_will = {
            .topic = s_avail_topic,
            .msg = HA_AVAILABILITY_OFFLINE,
            .msg_len = (int)strlen(HA_AVAILABILITY_OFFLINE),
            .qos = 1,
            .retain = 1,
        },
    };
    if (strlen(CONFIG_HAMB_BROKER_USERNAME) > 0) cfg.credentials.username = CONFIG_HAMB_BROKER_USERNAME;
    if (strlen(CONFIG_HAMB_BROKER_PASSWORD) > 0)
        cfg.credentials.authentication.password = CONFIG_HAMB_BROKER_PASSWORD;

    s_client = esp_mqtt_client_init(&cfg);
    if (!s_client) return ESP_FAIL;
    esp_err_t err = esp_mqtt_client_register_event(s_client, ESP_EVENT_ANY_ID, on_event, NULL);
    if (err == ESP_OK) err = esp_mqtt_client_start(s_client);
    return err;
}

bool mqtt_link_is_up(void)
{
    return atomic_load(&s_up);
}

bool mqtt_link_take_announce(void)
{
    return atomic_exchange(&s_announce, false);
}

void mqtt_link_request_announce(void)
{
    atomic_store(&s_announce, true);
}

int mqtt_link_publish(const char *topic, const char *payload, bool retain)
{
    if (!s_client || !atomic_load(&s_up)) return -1;
    return esp_mqtt_client_publish(s_client, topic, payload, 0, 1, retain ? 1 : 0);
}
