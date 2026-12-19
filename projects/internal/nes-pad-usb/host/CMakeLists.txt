# PC build of core/ plus its tests. No ESP32 toolchain needed.
cmake_minimum_required(VERSION 3.16)
project(nes_pad_usb_host C)
set(CMAKE_C_STANDARD 99)
set(CMAKE_C_STANDARD_REQUIRED ON)

if(MSVC)
  add_compile_options(/W4)
  add_compile_definitions(_CRT_SECURE_NO_WARNINGS)
else()
  add_compile_options(-Wall -Wextra)
endif()

add_executable(test_core test_core.c ../core/src/app_core.c ../core/src/nes_pad.c)
target_include_directories(test_core PRIVATE ../core/include)

add_executable(test_nes_pad test_nes_pad.c ../core/src/nes_pad.c ../core/src/app_core.c)
target_include_directories(test_nes_pad PRIVATE ../core/include)

enable_testing()
add_test(NAME core COMMAND test_core)
add_test(NAME nes_pad COMMAND test_nes_pad)

# Sentinel's independent acceptance tests (SPEC criteria 2-29), written from SPEC.md only.
add_executable(test_acceptance test_acceptance.c ../core/src/nes_pad.c ../core/src/app_core.c)
target_include_directories(test_acceptance PRIVATE ../core/include)
add_test(NAME acceptance COMMAND test_acceptance)
add_test(NAME static_checks COMMAND ${CMAKE_COMMAND} -DROOT=${CMAKE_CURRENT_SOURCE_DIR}/.. -P ${CMAKE_CURRENT_SOURCE_DIR}/check_static.cmake)
