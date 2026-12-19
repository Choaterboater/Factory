# PC build of core/ plus its tests. No ESP32 toolchain needed.
cmake_minimum_required(VERSION 3.16)
project(ha_mqtt_button_host C)
set(CMAKE_C_STANDARD 99)
set(CMAKE_C_STANDARD_REQUIRED ON)

if(MSVC)
  add_compile_options(/W4 /utf-8)
  add_compile_definitions(_CRT_SECURE_NO_WARNINGS)
else()
  add_compile_options(-Wall -Wextra)
endif()

add_executable(test_core test_core.c ../core/src/app_core.c)
target_include_directories(test_core PRIVATE ../core/include)

add_executable(test_ha test_ha.c ../core/src/ha_mqtt.c ../core/src/ha_timing.c)
target_include_directories(test_ha PRIVATE ../core/include)

enable_testing()
add_test(NAME core COMMAND test_core)
add_test(NAME ha COMMAND test_ha)

# Sentinel acceptance tests (independent of test_ha.c): core behaviour, and static layout checks.
add_executable(test_accept test_accept.c ../core/src/ha_mqtt.c ../core/src/ha_timing.c ../core/src/app_core.c)
target_include_directories(test_accept PRIVATE ../core/include)
add_test(NAME accept COMMAND test_accept ${CMAKE_CURRENT_SOURCE_DIR}/../SPEC.md)
add_test(NAME layout COMMAND ${CMAKE_COMMAND} -DROOT=${CMAKE_CURRENT_SOURCE_DIR}/.. -P ${CMAKE_CURRENT_SOURCE_DIR}/check_layout.cmake)
