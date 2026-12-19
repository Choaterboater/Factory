/* MQTT client for Home Assistant: broker settings from menuconfig, retained LWT "offline" on the
 * availability topic, and a subscription to HA's birth topic (<prefix>/status). */
#pragma once

#include <stdbool.h>

#include "esp_err.h"
#include "ha_mqtt.h"

/* ids must stay valid for the life of the program. */
esp_err_t mqtt_link_start(const ha_ids_t *ids);
bool mqtt_link_is_up(void);

/* True once after each connect and each time HA sends "online" on <prefix>/status: the caller should
 * then (re)publish the discovery configs, "online" and the temperature. Clears the request. */
bool mqtt_link_take_announce(void);
/* Ask for another announce (used when one of its publishes was refused). */
void mqtt_link_request_announce(void);

/* QoS 1 publish of a NUL-terminated payload. Returns the msg_id (>= 0) if the client accepted it, or -1.
 * Refuses while disconnected, so nothing is queued to go out late. */
int mqtt_link_publish(const char *topic, const char *payload, bool retain);
