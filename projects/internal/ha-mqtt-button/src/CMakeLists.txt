idf_component_register(
  SRCS "main.c" "led.c" "button.c" "tsens.c" "wifi.c" "mqtt_link.c"
       "../core/src/app_core.c" "../core/src/ha_mqtt.c" "../core/src/ha_timing.c"
  INCLUDE_DIRS "." "../core/include"
  REQUIRES esp_driver_rmt esp_driver_gpio esp_driver_tsens esp_timer esp_hw_support log
           esp_wifi esp_netif esp_event nvs_flash mqtt)
