# PC build of core/ plus its tests. No ESP32 toolchain needed.
cmake_minimum_required(VERSION 3.16)
project(factory_status_light_host C)
set(CMAKE_C_STANDARD 99)
set(CMAKE_C_STANDARD_REQUIRED ON)

if(MSVC)
  add_compile_options(/W4)
  add_compile_definitions(_CRT_SECURE_NO_WARNINGS) # test code uses plain strcpy/sprintf
else()
  add_compile_options(-Wall -Wextra)
endif()

add_executable(test_core test_core.c ../core/src/app_core.c ../core/src/status.c)
target_include_directories(test_core PRIVATE ../core/include)

enable_testing()
add_test(NAME core COMMAND test_core)

# Sentinel's acceptance tests: differential fuzz of the protocol against a SPEC reference model.
add_executable(test_acceptance test_acceptance.c ../core/src/app_core.c ../core/src/status.c)
target_include_directories(test_acceptance PRIVATE ../core/include)
add_test(NAME acceptance COMMAND test_acceptance)

# Sentinel's release 3 acceptance tests: model-based random sequences (feed / press / time) against a
# reference written from the SPEC tables and ack rules, plus encoder, ack line and debounce checks.
add_executable(test_acceptance_r3 test_acceptance_r3.c ../core/src/app_core.c ../core/src/status.c)
target_include_directories(test_acceptance_r3 PRIVATE ../core/include)
add_test(NAME acceptance_r3 COMMAND test_acceptance_r3)
