/* Home Assistant MQTT discovery: node id, topics and payloads. Plain C, no ESP-IDF headers.
 *
 * Every builder writes into buf[0..len-1], NUL-terminated, and returns the number of bytes written
 * (excluding the NUL), or -1 if len is too small. It never writes past buf[len-1]. */
#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define HA_NODE_PREFIX "habutton_"
#define HA_NODE_ID_LEN 21 /* "habutton_" + 12 hex digits */
#define HA_PREFIX_MAX 32  /* longest discovery prefix accepted */
#define HA_TOPIC_MAX 128  /* fits every topic with a HA_PREFIX_MAX prefix */
#define HA_PAYLOAD_MAX 768 /* fits both discovery configs */
#define HA_SW_VERSION "0.1.0"

#define HA_EVENT_PRESS_PAYLOAD "{\"event_type\":\"press\"}"
#define HA_AVAILABILITY_ONLINE "online"
#define HA_AVAILABILITY_OFFLINE "offline"

typedef struct {
    char node_id[HA_NODE_ID_LEN + 1];
    char prefix[HA_PREFIX_MAX + 1];
} ha_ids_t;

typedef enum {
    HA_TOPIC_AVAILABILITY,  /* <node>/availability */
    HA_TOPIC_BUTTON_EVENT,  /* <node>/button/event */
    HA_TOPIC_TEMP_STATE,    /* <node>/temperature/state */
    HA_TOPIC_EVENT_CONFIG,  /* <P>/event/<node>/button/config */
    HA_TOPIC_TEMP_CONFIG,   /* <P>/sensor/<node>/temperature/config */
    HA_TOPIC_HA_STATUS,     /* <P>/status */
} ha_topic_t;

/* Node id from the Wi-Fi STA MAC; prefix must be 1..32 chars of [A-Za-z0-9_-]. 0 on success, -1 if the
 * prefix is invalid (ids is then left zeroed). */
int ha_ids_init(ha_ids_t *ids, const uint8_t mac[6], const char *prefix);

int ha_topic(const ha_ids_t *ids, ha_topic_t kind, char *buf, size_t len);

/* Discovery configs (classic one-topic-per-entity form), exact bytes in SPEC.md. */
int ha_config_event(const ha_ids_t *ids, const char *sw_version, char *buf, size_t len);
int ha_config_temperature(const ha_ids_t *ids, const char *sw_version, char *buf, size_t len);

/* True when an incoming message (not NUL-terminated buffers) is HA's birth message: topic "<P>/status",
 * data "online". */
bool ha_is_ha_online(const ha_ids_t *ids, const char *topic, int topic_len, const char *data, int data_len);

/* Degrees Celsius to tenths of a degree, rounded half away from zero. */
int32_t ha_round_deci(float celsius);

/* Tenths of a degree as text with one decimal: 213 -> "21.3", -5 -> "-0.5", 0 -> "0.0". */
int ha_format_temp(int32_t deci, char *buf, size_t len);
