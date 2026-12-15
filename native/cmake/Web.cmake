# Keep the same three images as the native host. Only the two API entry
# points cross module boundaries, even where all three define a symbol.
set(site "${CMAKE_CURRENT_BINARY_DIR}/site")
include(cmake/Stream.cmake)
foreach(module IN ITEMS game client)
  set_target_properties(${module} PROPERTIES LIBRARY_OUTPUT_DIRECTORY "${site}"
      PREFIX "" SUFFIX ".wasm")
  target_sources(${module} PRIVATE web/module.c)
  target_link_options(${module} PRIVATE -sSIDE_MODULE=2 -Wl,--wrap=__cxa_atexit)
endforeach()
target_link_options(game PRIVATE -sEXPORTED_FUNCTIONS=_GetGameAPI -Wl,--wrap=atan2f)
target_link_options(client PRIVATE -sEXPORTED_FUNCTIONS=_GetCGameAPI)

set(sizes "${CMAKE_CURRENT_BINARY_DIR}/image_sizes.h")
set(reader "${CMAKE_CURRENT_SOURCE_DIR}/../tools/wasm_images.py")
add_custom_command(OUTPUT "${sizes}"
    COMMAND "${Python3_EXECUTABLE}" "${reader}" "${sizes}" $<TARGET_FILE:game> $<TARGET_FILE:client>
    DEPENDS game client "${reader}" VERBATIM)

target_include_directories(engine PRIVATE web)
target_sources(alice PRIVATE web/video.c web/gl.c web/events.c web/modules.c "${sizes}")
target_include_directories(alice PRIVATE web "${CMAKE_CURRENT_BINARY_DIR}")
target_link_libraries(alice PRIVATE game client)
set_target_properties(alice PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${site}" LINKER_LANGUAGE CXX)
# Use the standardized exception instructions for both C++ and longjmp.
set(wasm_eh -fwasm-exceptions -sWASM_LEGACY_EXCEPTIONS=0 -sSUPPORT_LONGJMP=wasm)
foreach(target IN ITEMS game client engine alice)
  target_compile_options(${target} PRIVATE ${wasm_eh})
  target_link_options(${target} PRIVATE ${wasm_eh} $<$<CONFIG:Debug>:-g2>)
endforeach()
target_link_options(alice PRIVATE
    -sMAIN_MODULE=2 -sMODULARIZE=1 -sEXPORT_NAME=Alice -sENVIRONMENT=worker
    -sINVOKE_RUN=0 -sEXIT_RUNTIME=0 -sALLOW_MEMORY_GROWTH=1 -sSTACK_SIZE=8388608
    -sINITIAL_MEMORY=134217728 -sMIN_WEBGL_VERSION=2 -sMAX_WEBGL_VERSION=2
    -sEXPORTED_RUNTIME_METHODS=FS,WORKERFS,IDBFS,callMain,ccall,GL -lworkerfs.js -lidbfs.js
    $<$<CONFIG:Debug>:-sASSERTIONS=1>)

foreach(file IN ITEMS index.html style.css media.js movie.js player.js worker.js saves.js stream.js fetch-media.js)
  configure_file("web/site/${file}" "${site}/${file}" COPYONLY)
endforeach()
configure_file(macos/Alice.svg "${site}/Alice.svg" COPYONLY)
foreach(lib IN ITEMS sdl3 sdl3_mixer)
  configure_file("${${lib}_SOURCE_DIR}/LICENSE.txt" "${site}/LICENSE-${lib}.txt" COPYONLY)
endforeach()
