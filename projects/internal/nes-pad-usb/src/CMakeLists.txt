# espressif/esp_tinyusb comes from idf_component.yml; the component manager adds it to this component.
idf_component_register(
  SRCS "main.c" "led.c" "nes_pad_gpio.c" "usb_hid.c" "../core/src/app_core.c" "../core/src/nes_pad.c"
  INCLUDE_DIRS "." "../core/include"
  REQUIRES esp_driver_rmt esp_driver_gpio esp_rom esp_hw_support esp_timer log)
