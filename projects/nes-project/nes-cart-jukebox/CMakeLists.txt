cmake_minimum_required(VERSION 3.16)
project(nes_cart_jukebox C)
set(CMAKE_C_STANDARD 99)
set(CMAKE_C_STANDARD_REQUIRED ON)

if(MSVC)
  add_compile_options(/W4 /wd4100 /D_CRT_SECURE_NO_WARNINGS)
else()
  add_compile_options(-Wall -Wextra -O2)
endif()

add_library(nesjb_core STATIC
  core/src/cpu6502.c
  core/src/apu.c
  core/src/nsf.c
  core/src/cartdump.c
  core/src/mapper.c
  core/src/jukebox.c)
target_include_directories(nesjb_core PUBLIC core/include)
# nsf.c compiles mapper.c into itself unless this is set (the firmware component lists only nsf.c).
target_compile_definitions(nesjb_core PRIVATE NESJB_HAVE_MAPPER_C)

add_executable(nesjb_render host/nesjb_render.c)
target_link_libraries(nesjb_render nesjb_core)
if(NOT MSVC)
  target_link_libraries(nesjb_render m)
endif()
target_include_directories(nesjb_render PRIVATE host)

add_executable(test_core tests/test_core.c)
target_link_libraries(test_core nesjb_core)
target_include_directories(test_core PRIVATE host)

enable_testing()
add_test(NAME core COMMAND test_core ${CMAKE_SOURCE_DIR}/tests/data)
set_tests_properties(core PROPERTIES TIMEOUT 300)
