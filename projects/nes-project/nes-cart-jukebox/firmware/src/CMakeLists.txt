# NESJB_SELFTEST=1 (set by [env:selftest] in platformio.ini) builds the bring-up self-test
# (../selftest/selftest_main.c) in place of main.c; everything else is shared.
if(NESJB_SELFTEST)
  set(NESJB_APP "../selftest/selftest_main.c")
else()
  set(NESJB_APP "main.c")
endif()
idf_component_register(
  SRCS "${NESJB_APP}" "cartbus.c" "audio.c" "buttons.c" "cartdb_gen.c"
       "../../core/src/cpu6502.c" "../../core/src/apu.c" "../../core/src/nsf.c" "../../core/src/cartdump.c"
  INCLUDE_DIRS "." "../../core/include"
  REQUIRES esp_driver_gpio esp_driver_spi esp_driver_i2s esp_timer esp_psram esp_rom log)
target_compile_options(${COMPONENT_LIB} PRIVATE -O2)
