idf_component_register(
  SRCS "main.c" "led.c" "../core/src/app_core.c"
  INCLUDE_DIRS "." "../core/include"
  REQUIRES esp_driver_rmt esp_timer log)
