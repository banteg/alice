cmake_minimum_required(VERSION 3.22)
project(AliceNative LANGUAGES C CXX)
set(CMAKE_C_STANDARD 11)
set(CMAKE_CXX_STANDARD 98)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)
set(src "${CMAKE_CURRENT_BINARY_DIR}/source")
find_package(Python3 3.11 REQUIRED COMPONENTS Interpreter)
set(stager "${CMAKE_CURRENT_SOURCE_DIR}/../tools/stage_port.py")
set(overlays "${CMAKE_CURRENT_SOURCE_DIR}/../overlays")
file(GLOB port_patches CONFIGURE_DEPENDS "${overlays}/port/*.patch")
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS "${stager}"
    ${port_patches}
    "${CMAKE_CURRENT_SOURCE_DIR}/../tools/overlays.py"
    "${CMAKE_CURRENT_SOURCE_DIR}/../tools/audio_policy.py"
    "${CMAKE_CURRENT_SOURCE_DIR}/../tools/render_fixes.py"
    "${CMAKE_CURRENT_SOURCE_DIR}/../tools/widescreen.py")
option(ALICE_AUTOMATION "Enable the local test driver and campaign observations" OFF)
if(ALICE_AUTOMATION)
  set(stage_options --automation)
  file(GLOB automation_patches CONFIGURE_DEPENDS "${overlays}/automation/*.patch")
  set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS ${automation_patches})
endif()
execute_process(COMMAND "${Python3_EXECUTABLE}" "${stager}" "${src}" ${stage_options} COMMAND_ERROR_IS_FATAL ANY)
include("${src}/projects.cmake")
function(recovered target)
  target_include_directories(${target} PRIVATE port "${src}" "${src}/cgame" "${src}/common"
    "${src}/fgame" "${src}/qcommon" "${src}/renderer" "${src}/win32")
  target_compile_definitions(${target} PRIVATE NDEBUG _LIB)
  target_compile_options(${target} PRIVATE
    -include "${CMAKE_CURRENT_SOURCE_DIR}/port/compat.h" -fno-strict-aliasing -fwrapv
    -ffp-contract=off -fno-fast-math -fvisibility=hidden $<$<COMPILE_LANGUAGE:CXX>:-fno-operator-names> $<$<COMPILE_LANGUAGE:CXX>:-fdelayed-template-parsing> -Wno-unknown-pragmas
    -Wno-writable-strings -Wno-deprecated-declarations -Wno-missing-braces
    -Wno-unused-value -Wno-invalid-source-encoding -Wno-parentheses)
endfunction()
foreach(module IN ITEMS game client)
  add_library(${module} SHARED ${${module}_sources} port/math.c port/random.c)
  recovered(${module})
endforeach()
target_compile_definitions(game PRIVATE GAME_DLL)
target_compile_definitions(client PRIVATE CGAME_DLL)

include(cmake/Dependencies.cmake)
enable_testing()
add_executable(aspect_test port/aspect_test.c)
add_test(NAME aspect_ratio COMMAND aspect_test)
add_executable(frame_clock_test port/frame_clock_test.c)
add_test(NAME frame_clock COMMAND frame_clock_test)
add_executable(disk_test port/disk_test.c port/disk.c)
add_test(NAME save_space COMMAND disk_test)
add_executable(vector_test port/vector_test.cpp)
recovered(vector_test)
add_test(NAME script_vectors COMMAND vector_test)
add_executable(lighting_test port/lighting_test.c)
add_test(NAME scene_lighting COMMAND lighting_test)
add_executable(random_test port/random_test.c port/random.c)
add_test(NAME crt_random COMMAND random_test)
add_executable(module_test port/module_test.c)
recovered(module_test)
target_link_libraries(module_test PRIVATE SDL3::SDL3)
add_dependencies(module_test game client)
add_test(NAME module_api COMMAND module_test $<TARGET_FILE:game> $<TARGET_FILE:client>)

find_package(OpenGL REQUIRED)
add_library(engine OBJECT ${engine_sources} port/math.c port/random.c)
recovered(engine)
target_link_libraries(engine PUBLIC SDL3::SDL3 OpenGL::GL)
add_dependencies(engine game client)

add_executable(alice port/main.c port/replay.c port/system.c port/disk.c port/media.c
    port/input.c port/gamepad.c port/pad_gyro.c port/pad_hints.c port/virtual_pad.c
    port/video.c port/window_gamma.c port/targets.c port/audio.c)
recovered(alice)
if(ALICE_AUTOMATION)
  target_sources(alice PRIVATE port/alias_test.c)
  target_compile_definitions(alice PRIVATE ALICE_AUTOMATION)
  add_test(NAME sound_aliases COMMAND alice --alias-vectors)
  add_test(NAME automation COMMAND "${Python3_EXECUTABLE}"
      "${CMAKE_CURRENT_SOURCE_DIR}/../tests/automation.py" $<TARGET_FILE:alice>)
endif()
add_dependencies(alice game client)
target_link_libraries(alice PRIVATE engine SDL3_mixer::SDL3_mixer)
if(APPLE)
  target_link_libraries(alice PRIVATE "-framework CoreFoundation" "-framework CoreGraphics")
endif()
target_compile_definitions(alice PRIVATE GAME_MODULE="$<TARGET_FILE_NAME:game>"
    CLIENT_MODULE="$<TARGET_FILE_NAME:client>")

install(TARGETS alice game client RUNTIME DESTINATION bin LIBRARY DESTINATION bin)
add_test(NAME media_selection COMMAND "${Python3_EXECUTABLE}"
    "${CMAKE_CURRENT_SOURCE_DIR}/../tests/media.py" $<TARGET_FILE:alice>)

option(ALICE_ASAN "Instrument the host, engine and both modules with AddressSanitizer" OFF)
if(ALICE_ASAN)
  foreach(target IN ITEMS alice engine game client module_test lighting_test frame_clock_test disk_test vector_test)
    target_compile_options(${target} PRIVATE -fsanitize=address -fno-omit-frame-pointer)
    target_link_options(${target} PRIVATE -fsanitize=address)
  endforeach()
endif()
