/* Wi-Fi station using CONFIG_HAMB_WIFI_SSID / CONFIG_HAMB_WIFI_PASSWORD; reconnects whenever it drops. */
#pragma once

#include <stdbool.h>

#include "esp_err.h"

/* Needs nvs_flash_init, esp_netif_init and the default event loop first. */
esp_err_t wifi_start(void);
bool wifi_is_up(void); /* true while the station has an IP address */
