#include "ha_mqtt.h"

#include <stdio.h>
#include <string.h>

/* snprintf result to the builder contract: byte count, or -1 if it did not fit. */
static int fit(int n, size_t len)
{
    return (n < 0 || (size_t)n >= len) ? -1 : n;
}

static bool prefix_ok(const char *p)
{
    size_t n = p ? strlen(p) : 0;
    if (n == 0 || n > HA_PREFIX_MAX) return false;
    for (size_t i = 0; i < n; i++) {
        char c = p[i];
        bool ok = (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') || c == '_' ||
                  c == '-';
        if (!ok) return false;
    }
    return true;
}

int ha_ids_init(ha_ids_t *ids, const uint8_t mac[6], const char *prefix)
{
    memset(ids, 0, sizeof *ids);
    if (!prefix_ok(prefix)) return -1;
    snprintf(ids->node_id, sizeof ids->node_id, HA_NODE_PREFIX "%02x%02x%02x%02x%02x%02x", mac[0], mac[1],
             mac[2], mac[3], mac[4], mac[5]);
    memcpy(ids->prefix, prefix, strlen(prefix) + 1);
    return 0;
}

int ha_topic(const ha_ids_t *ids, ha_topic_t kind, char *buf, size_t len)
{
    const char *n = ids->node_id, *p = ids->prefix;
    int r;
    switch (kind) {
    case HA_TOPIC_AVAILABILITY: r = snprintf(buf, len, "%s/availability", n); break;
    case HA_TOPIC_BUTTON_EVENT: r = snprintf(buf, len, "%s/button/event", n); break;
    case HA_TOPIC_TEMP_STATE: r = snprintf(buf, len, "%s/temperature/state", n); break;
    case HA_TOPIC_EVENT_CONFIG: r = snprintf(buf, len, "%s/event/%s/button/config", p, n); break;
    case HA_TOPIC_TEMP_CONFIG: r = snprintf(buf, len, "%s/sensor/%s/temperature/config", p, n); break;
    case HA_TOPIC_HA_STATUS: r = snprintf(buf, len, "%s/status", p); break;
    default: return -1;
    }
    return fit(r, len);
}

/* The device block shared by both configs; %s are node id (identifiers) and sw_version. */
#define HA_DEVICE_FMT                                                                                     \
    "\"device\":{\"identifiers\":[\"%s\"],\"name\":\"ESP32-S3 Button\",\"manufacturer\":\"Espressif\","  \
    "\"model\":\"ESP32-S3-DevKitC-1\",\"sw_version\":\"%s\"}"

int ha_config_event(const ha_ids_t *ids, const char *sw_version, char *buf, size_t len)
{
    const char *n = ids->node_id;
    int r = snprintf(buf, len,
                     "{\"name\":\"Button\",\"unique_id\":\"%s_button\",\"device_class\":\"button\","
                     "\"event_types\":[\"press\"],\"state_topic\":\"%s/button/event\","
                     "\"availability_topic\":\"%s/availability\"," HA_DEVICE_FMT "}",
                     n, n, n, n, sw_version);
    return fit(r, len);
}

int ha_config_temperature(const ha_ids_t *ids, const char *sw_version, char *buf, size_t len)
{
    const char *n = ids->node_id;
    int r = snprintf(buf, len,
                     "{\"name\":\"Chip temperature\",\"unique_id\":\"%s_temperature\","
                     "\"device_class\":\"temperature\",\"state_class\":\"measurement\","
                     "\"unit_of_measurement\":\"\xC2\xB0" "C\",\"suggested_display_precision\":1,"
                     "\"entity_category\":\"diagnostic\",\"state_topic\":\"%s/temperature/state\","
                     "\"availability_topic\":\"%s/availability\"," HA_DEVICE_FMT "}",
                     n, n, n, n, sw_version);
    return fit(r, len);
}

bool ha_is_ha_online(const ha_ids_t *ids, const char *topic, int topic_len, const char *data, int data_len)
{
    static const char suffix[] = "/status", online[] = HA_AVAILABILITY_ONLINE;
    size_t plen = strlen(ids->prefix), slen = sizeof suffix - 1, olen = sizeof online - 1;
    if (!topic || !data || topic_len < 0 || data_len < 0) return false;
    if ((size_t)topic_len != plen + slen || (size_t)data_len != olen) return false;
    return memcmp(topic, ids->prefix, plen) == 0 && memcmp(topic + plen, suffix, slen) == 0 &&
           memcmp(data, online, olen) == 0;
}

int32_t ha_round_deci(float celsius)
{
    double x = (double)celsius * 10.0;
    return (int32_t)(x >= 0.0 ? x + 0.5 : x - 0.5);
}

int ha_format_temp(int32_t deci, char *buf, size_t len)
{
    int64_t mag = deci < 0 ? -(int64_t)deci : (int64_t)deci;
    int r = snprintf(buf, len, "%s%ld.%ld", deci < 0 ? "-" : "", (long)(mag / 10), (long)(mag % 10));
    return fit(r, len);
}
