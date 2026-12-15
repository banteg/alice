# Only the web target needs these decoders.
if(POLICY CMP0135)
  cmake_policy(SET CMP0135 NEW)
endif()
set(ALICE_CODEC_ARCHIVES "" CACHE PATH "Optional directory of pinned web codec source archives")
function(alice_codec name url sha)
  if(ALICE_CODEC_ARCHIVES)
    get_filename_component(archive "${url}" NAME)
    set(url "${ALICE_CODEC_ARCHIVES}/${archive}")
  endif()
  FetchContent_Declare(${name} URL "${url}" URL_HASH "SHA256=${sha}" TLS_VERIFY ON)
endfunction()
alice_codec(libwebp https://storage.googleapis.com/downloads.webmproject.org/releases/webp/libwebp-1.6.0.tar.gz
            e4ab7009bf0629fd11982d4c2aa83964cf244cffba7347ecd39019a9e38c4564)
alice_codec(opus https://downloads.xiph.org/releases/opus/opus-1.6.1.tar.gz
            6ffcb593207be92584df15b32466ed64bbec99109f007c82205f0194572411a1)
foreach(tool ANIM_UTILS CWEBP DWEBP GIF2WEBP IMG2WEBP VWEBP WEBPINFO LIBWEBPMUX WEBPMUX EXTRAS)
  set(WEBP_BUILD_${tool} OFF)
endforeach()
set(WEBP_USE_THREAD OFF)
set(OPUS_DISABLE_INTRINSICS ON)
set(OPUS_INSTALL_PKG_CONFIG_MODULE OFF)
set(OPUS_INSTALL_CMAKE_CONFIG_MODULE OFF)
FetchContent_MakeAvailable(libwebp opus)
foreach(lib libwebp opus)
  configure_file("${${lib}_SOURCE_DIR}/COPYING" "${site}/LICENSE-${lib}.txt" COPYONLY)
endforeach()
configure_file("${libwebp_SOURCE_DIR}/PATENTS" "${site}/PATENTS-libwebp.txt" COPYONLY)
target_link_libraries(alice PRIVATE webpdecoder opus)
target_include_directories(alice PRIVATE "${sdl3_mixer_SOURCE_DIR}/src/dr_libs")
target_sources(alice PRIVATE web/stream.c web/music.c)

# Separate fallback for browsers without AV1 in WebCodecs.
alice_codec(libaom https://storage.googleapis.com/aom-releases/libaom-3.15.2.tar.gz
            67bb54b245f33ed98600e08269e6139986e48114e14042474ddd8885801dfddc)
set(AOM_TARGET_CPU generic CACHE STRING "")
foreach(option IN ITEMS CONFIG_AV1_ENCODER CONFIG_MULTITHREAD CONFIG_RUNTIME_CPU_DETECT
                        CONFIG_AV1_HIGHBITDEPTH CONFIG_WEBM_IO ENABLE_APPS ENABLE_EXAMPLES ENABLE_TOOLS ENABLE_TESTS ENABLE_DOCS)
  set(${option} 0 CACHE STRING "" FORCE)
endforeach()
# libaom writes its compiler options into the global CMake cache.
string(TOUPPER "${CMAKE_BUILD_TYPE}" config)
foreach(lang IN ITEMS C CXX)
  set(saved_${lang} "${CMAKE_${lang}_FLAGS_${config}}")
endforeach()
FetchContent_MakeAvailable(libaom)
foreach(lang IN ITEMS C CXX)
  set(CMAKE_${lang}_FLAGS_${config} "${saved_${lang}}" CACHE STRING "Flags for ${config} builds" FORCE)
endforeach()
foreach(file IN ITEMS LICENSE PATENTS)
  configure_file("${libaom_SOURCE_DIR}/${file}" "${site}/${file}-aom.txt" COPYONLY)
endforeach()

alice_codec(libogg https://downloads.xiph.org/releases/ogg/libogg-1.3.6.tar.gz
            83e6704730683d004d20e21b8f7f55dcb3383cdf84c0daedf30bde175f774638)
alice_codec(opusfile https://downloads.xiph.org/releases/opus/opusfile-0.12.tar.gz
            118d8601c12dd6a44f52423e68ca9083cc9f2bfe72da7a8c1acb22a80ae3550b)
set(BUILD_TESTING OFF)
FetchContent_MakeAvailable(libogg opusfile)
add_library(alice_opusfile STATIC
  "${opusfile_SOURCE_DIR}/src/opusfile.c" "${opusfile_SOURCE_DIR}/src/info.c"
  "${opusfile_SOURCE_DIR}/src/stream.c" "${opusfile_SOURCE_DIR}/src/internal.c")
target_include_directories(alice_opusfile PUBLIC "${opusfile_SOURCE_DIR}/include")
target_link_libraries(alice_opusfile PUBLIC opus ogg)
foreach(lib IN ITEMS libogg opusfile)
  configure_file("${${lib}_SOURCE_DIR}/COPYING" "${site}/LICENSE-${lib}.txt" COPYONLY)
endforeach()
target_link_libraries(alice PRIVATE alice_opusfile)

add_executable(av1 web/av1.c)
set_target_properties(av1 PROPERTIES RUNTIME_OUTPUT_DIRECTORY "${site}")
target_include_directories(av1 PRIVATE "${libaom_SOURCE_DIR}")
target_link_libraries(av1 PRIVATE aom)
target_link_options(av1 PRIVATE --no-entry -sENVIRONMENT=worker -sMODULARIZE=1 -sSTACK_SIZE=2097152
    -sEXPORT_NAME=AliceAV1 -sEXPORTED_RUNTIME_METHODS=HEAPU8 -sALLOW_MEMORY_GROWTH=1)
