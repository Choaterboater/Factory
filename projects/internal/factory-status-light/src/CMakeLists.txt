idf_component_register(
  SRCS "main.c" "led.c" "console_in.c" "button.c" "../core/src/app_core.c" "../core/src/status.c"
  INCLUDE_DIRS "." "../core/include"
  REQUIRES esp_driver_gpio esp_driver_rmt esp_driver_uart esp_timer log)
