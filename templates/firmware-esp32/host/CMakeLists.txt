# PC build of core/ plus its tests. No ESP32 toolchain needed.
cmake_minimum_required(VERSION 3.16)
project({{project_module}}_host C)
set(CMAKE_C_STANDARD 99)
set(CMAKE_C_STANDARD_REQUIRED ON)

if(MSVC)
  add_compile_options(/W4)
else()
  add_compile_options(-Wall -Wextra)
endif()

add_executable(test_core test_core.c ../core/src/app_core.c)
target_include_directories(test_core PRIVATE ../core/include)

enable_testing()
add_test(NAME core COMMAND test_core)
