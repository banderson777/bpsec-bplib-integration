cmake_minimum_required(VERSION 3.16)
project(bpsec_bplib_adapter C)

set(BSL_ROOT "${CMAKE_CURRENT_LIST_DIR}/../BSL" CACHE PATH "BSL checkout")
set(BPLIB_ROOT "${CMAKE_CURRENT_LIST_DIR}/../bplib" CACHE PATH "BPLib checkout")
set(BSL_BUILD "${BSL_ROOT}/build/default" CACHE PATH "BSL build directory")
set(BPLIB_BUILD "${BPLIB_ROOT}/build" CACHE PATH "BPLib build directory")
# Use the staged package's include and library paths on clean checkouts.
find_package(qcbor 1.6 CONFIG REQUIRED HINTS "${BSL_ROOT}/testroot/usr")

add_executable(bpsec_bplib_smoke main.c bplib_bsl_adapter.c)
target_include_directories(bpsec_bplib_smoke PRIVATE
  "${BSL_ROOT}/src" "${BSL_BUILD}/src"
  "${BPLIB_ROOT}/inc" "${BPLIB_ROOT}/version/inc"
  "${BPLIB_ROOT}/ci/mem/inc" "${BPLIB_ROOT}/ci/eid/inc"
  "${BPLIB_ROOT}/ci/crc/inc" "${BPLIB_ROOT}/ci/time/inc"
  "${BPLIB_ROOT}/ci/rbt/inc" "${BPLIB_ROOT}/ci/qm/inc"
  "${BPLIB_ROOT}/bpa/ct/inc" "${BPLIB_ROOT}/aa/arp/inc")
target_include_directories(bpsec_bplib_smoke PRIVATE "${BSL_ROOT}/testroot/usr/include/m-lib")
target_link_directories(bpsec_bplib_smoke PRIVATE
  "${BSL_BUILD}/src" "${BPLIB_BUILD}" "${BPLIB_ROOT}/osal-staging/usr/lib"
  "${BSL_ROOT}/testroot/usr/lib/x86_64-linux-gnu")
if (WIN32)
  target_link_libraries(bpsec_bplib_smoke PRIVATE bsl_front bsl_dynamic bsl_mock_bpa qcbor::qcbor sqlite3)
else()
  target_link_libraries(bpsec_bplib_smoke PRIVATE
    bsl_front bsl_dynamic bsl_mock_bpa qcbor::qcbor sqlite3 m pthread dl rt)
endif()

find_package(Python3 COMPONENTS Interpreter)

# The native mission selects the same option in its global build options.
option(BPNODE_ENABLE_EPP "Build the CCSDS packet adapter and Linux test channel" OFF)
if(BPNODE_ENABLE_EPP)
  add_library(bplib_epp_cla SHARED bplib_epp_cla.c)
  target_compile_features(bplib_epp_cla PRIVATE c_std_11)
  target_compile_options(bplib_epp_cla PRIVATE -Wall -Wextra -Wpedantic)
  add_executable(epp_test_peer epp_test_peer.c)
  target_link_libraries(epp_test_peer PRIVATE bplib_epp_cla)
  if(Python3_Interpreter_FOUND)
    add_test(NAME epp_regression COMMAND "${Python3_EXECUTABLE}"
      "${CMAKE_CURRENT_SOURCE_DIR}/test_epp.py" "$<TARGET_FILE:bplib_epp_cla>")
    set_tests_properties(epp_regression PROPERTIES TIMEOUT 15)
  endif()
endif()
option(BPNODE_ENABLE_LTP "Build the Linux LTP/UDP CLA and its tests" OFF)
if(BPNODE_ENABLE_LTP)
  add_library(bplib_ltp_cla SHARED bplib_ltp_cla.c)
  target_compile_features(bplib_ltp_cla PRIVATE c_std_11)
  target_compile_options(bplib_ltp_cla PRIVATE -Wall -Wextra -Wpedantic)
  if(BPNODE_ENABLE_EPP)
    target_link_libraries(bplib_ltp_cla PRIVATE bplib_epp_cla)
    target_compile_definitions(bplib_ltp_cla PUBLIC BPNODE_ENABLE_EPP)
  endif()
  add_executable(ltp_test_peer ltp_test_peer.c)
  target_link_libraries(ltp_test_peer PRIVATE bplib_ltp_cla)
  if(Python3_Interpreter_FOUND)
    add_test(NAME ltp_regression COMMAND "${Python3_EXECUTABLE}"
      "${CMAKE_CURRENT_SOURCE_DIR}/test_ltp.py" "$<TARGET_FILE:bplib_ltp_cla>")
    set_tests_properties(ltp_regression PROPERTIES TIMEOUT 20)
  endif()
endif()
if (Python3_Interpreter_FOUND)
  add_test(NAME video_security_regression
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_LIST_DIR}/../client-test/test_security.py")
  set_tests_properties(video_security_regression PROPERTIES TIMEOUT 60 ENVIRONMENT "PYTHONDONTWRITEBYTECODE=1")
  if (NOT WIN32)
    add_test(NAME deployment_health_regression
      COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_LIST_DIR}/../demo/test_node_health.py")
    set_tests_properties(deployment_health_regression PROPERTIES TIMEOUT 10 ENVIRONMENT "PYTHONDONTWRITEBYTECODE=1")
    # Exercise the stream's record and playlist contracts without FFmpeg or a display.
    add_test(NAME five_node_stream_regression
      COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_LIST_DIR}/../demo/test_five_node_stream.py")
    set_tests_properties(five_node_stream_regression PROPERTIES TIMEOUT 10 ENVIRONMENT "PYTHONDONTWRITEBYTECODE=1")
  endif()
endif()
set_target_properties(bpsec_bplib_smoke PROPERTIES BUILD_RPATH
  "${BSL_BUILD}/src;${BPLIB_BUILD};${BPLIB_ROOT}/osal-staging/usr/lib;${BSL_ROOT}/testroot/usr/lib/x86_64-linux-gnu")
target_compile_features(bpsec_bplib_smoke PRIVATE c_std_99)
target_compile_definitions(bpsec_bplib_smoke PRIVATE WIRE_FIXTURE=\"${BSL_ROOT}/test/fuzz_mock_bpa_bpv7_cbor-corpus/rfc9173-exA14.cbor\")
target_compile_options(bpsec_bplib_smoke PRIVATE -Wall -Wextra -Wpedantic)
enable_testing()
option(BPNODE_ENABLE_SPP "Build standalone BP space packet adapter and stream peer" OFF)
if(BPNODE_ENABLE_SPP)
  add_library(bplib_spp_cla STATIC bplib_spp_cla.c)
  target_include_directories(bplib_spp_cla PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}")
  add_executable(spp_peer spp_peer.c)
  target_link_libraries(spp_peer PRIVATE bplib_spp_cla)
  add_executable(spp_api_test spp_api_test.c)
  target_link_libraries(spp_api_test PRIVATE bplib_spp_cla)
  if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
    target_sources(spp_api_test PRIVATE bplib_epp_cla.c)
    target_compile_definitions(spp_api_test PRIVATE BPNODE_ENABLE_SPP)
  endif()
  add_test(NAME spp_api COMMAND spp_api_test)
  set_tests_properties(spp_api PROPERTIES TIMEOUT 10)
  if(Python3_Interpreter_FOUND)
    add_test(NAME spp_regression COMMAND "${Python3_EXECUTABLE}"
      "${CMAKE_CURRENT_SOURCE_DIR}/../demo/check_spp.py" --peer "$<TARGET_FILE:spp_peer>")
  endif()
endif()
add_executable(bpnode_demo_window_test bpnode_demo_window_test.c)
target_include_directories(bpnode_demo_window_test PRIVATE "${CMAKE_CURRENT_LIST_DIR}/../bpnode/fsw/src")
add_test(NAME bpnode_demo_window COMMAND bpnode_demo_window_test)
add_test(NAME bpsec_bplib_smoke COMMAND bpsec_bplib_smoke)

if (NOT WIN32)
add_executable(bplib_tcp_cla_smoke tcp_cla_smoke.c bplib_tcp_cla.c)
target_include_directories(bplib_tcp_cla_smoke PRIVATE
  "${BPLIB_ROOT}/inc" "${BPLIB_ROOT}/cla/inc"
  "${BPLIB_ROOT}/ci/eid/inc" "${BPLIB_ROOT}/ci/qm/inc"
  "${BPLIB_ROOT}/ci/mem/inc" "${BPLIB_ROOT}/ci/crc/inc"
  "${BPLIB_ROOT}/ci/time/inc" "${BPLIB_ROOT}/ci/rbt/inc"
  "${BPLIB_ROOT}/ci/em/inc"
  "${BPLIB_ROOT}/bpa/ct/inc"
  "${BPLIB_ROOT}/aa/arp/inc")
target_compile_features(bplib_tcp_cla_smoke PRIVATE c_std_99)
target_compile_options(bplib_tcp_cla_smoke PRIVATE -Wall -Wextra -Wpedantic)
if (WIN32)
  target_link_libraries(bplib_tcp_cla_smoke PRIVATE ws2_32)
else()
  target_link_libraries(bplib_tcp_cla_smoke PRIVATE pthread)
endif()
add_test(NAME bplib_tcp_cla_smoke COMMAND bplib_tcp_cla_smoke)

if (CMAKE_SYSTEM_NAME STREQUAL "Linux")
  add_executable(stcp_chain_c EXCLUDE_FROM_ALL ../scripts/stcp_chain.c bplib_tcp_cla.c)
  target_include_directories(stcp_chain_c PRIVATE "${CMAKE_CURRENT_LIST_DIR}"
    $<TARGET_PROPERTY:bplib_tcp_cla_smoke,INCLUDE_DIRECTORIES>)
  target_compile_options(stcp_chain_c PRIVATE -O3 -Wall -Wextra)
  target_link_libraries(stcp_chain_c PRIVATE pthread)
endif()

add_executable(tcpclv4_chain_smoke tcpclv4_chain_smoke.c bplib_tcp_cla.c)
target_include_directories(tcpclv4_chain_smoke PRIVATE
  "${BPLIB_ROOT}/inc" "${BPLIB_ROOT}/cla/inc"
  "${BPLIB_ROOT}/ci/eid/inc" "${BPLIB_ROOT}/ci/qm/inc"
  "${BPLIB_ROOT}/ci/mem/inc" "${BPLIB_ROOT}/ci/crc/inc"
  "${BPLIB_ROOT}/ci/time/inc" "${BPLIB_ROOT}/ci/rbt/inc"
  "${BPLIB_ROOT}/ci/em/inc" "${BPLIB_ROOT}/bpa/ct/inc"
  "${BPLIB_ROOT}/aa/arp/inc")
target_compile_features(tcpclv4_chain_smoke PRIVATE c_std_99)
target_compile_options(tcpclv4_chain_smoke PRIVATE -Wall -Wextra -Wpedantic)
target_link_libraries(tcpclv4_chain_smoke PRIVATE pthread)
add_test(NAME tcpclv4_chain_smoke COMMAND tcpclv4_chain_smoke)

add_executable(tcpclv4_stcp_chain_smoke tcpclv4_stcp_chain_smoke.c bplib_tcp_cla.c)
target_include_directories(tcpclv4_stcp_chain_smoke PRIVATE
  "${BPLIB_ROOT}/inc" "${BPLIB_ROOT}/cla/inc"
  "${BPLIB_ROOT}/ci/eid/inc" "${BPLIB_ROOT}/ci/qm/inc"
  "${BPLIB_ROOT}/ci/mem/inc" "${BPLIB_ROOT}/ci/crc/inc"
  "${BPLIB_ROOT}/ci/time/inc" "${BPLIB_ROOT}/ci/rbt/inc"
  "${BPLIB_ROOT}/ci/em/inc" "${BPLIB_ROOT}/bpa/ct/inc"
  "${BPLIB_ROOT}/aa/arp/inc")
target_compile_features(tcpclv4_stcp_chain_smoke PRIVATE c_std_99)
target_compile_options(tcpclv4_stcp_chain_smoke PRIVATE -Wall -Wextra -Wpedantic)
target_link_libraries(tcpclv4_stcp_chain_smoke PRIVATE pthread)
add_test(NAME tcpclv4_stcp_chain_smoke COMMAND tcpclv4_stcp_chain_smoke)

add_executable(tcpclv4_stcp_hdtn_chain_smoke tcpclv4_stcp_hdtn_chain_smoke.c bplib_tcp_cla.c)
target_include_directories(tcpclv4_stcp_hdtn_chain_smoke PRIVATE
  "${BPLIB_ROOT}/inc" "${BPLIB_ROOT}/cla/inc"
  "${BPLIB_ROOT}/ci/eid/inc" "${BPLIB_ROOT}/ci/qm/inc"
  "${BPLIB_ROOT}/ci/mem/inc" "${BPLIB_ROOT}/ci/crc/inc"
  "${BPLIB_ROOT}/ci/time/inc" "${BPLIB_ROOT}/ci/rbt/inc"
  "${BPLIB_ROOT}/ci/em/inc" "${BPLIB_ROOT}/bpa/ct/inc"
  "${BPLIB_ROOT}/aa/arp/inc")
target_compile_features(tcpclv4_stcp_hdtn_chain_smoke PRIVATE c_std_99)
target_compile_options(tcpclv4_stcp_hdtn_chain_smoke PRIVATE -Wall -Wextra -Wpedantic)
target_link_libraries(tcpclv4_stcp_hdtn_chain_smoke PRIVATE pthread)
add_test(NAME tcpclv4_stcp_hdtn_chain_smoke COMMAND tcpclv4_stcp_hdtn_chain_smoke)
endif()

# Compile the BPLib queue bridge as part of this integration project. The
# final executable supplies BPLib's platform tasking and callback dependencies.
add_library(bplib_tcp_cla OBJECT bplib_tcp_cla.c bplib_tcp_cla_bplib.c)
target_include_directories(bplib_tcp_cla PRIVATE
  "${BPLIB_ROOT}/inc" "${BPLIB_ROOT}/cla/inc"
  "${BPLIB_ROOT}/ci/eid/inc" "${BPLIB_ROOT}/ci/qm/inc"
  "${BPLIB_ROOT}/ci/mem/inc" "${BPLIB_ROOT}/ci/crc/inc"
  "${BPLIB_ROOT}/ci/time/inc" "${BPLIB_ROOT}/ci/rbt/inc"
  "${BPLIB_ROOT}/ci/em/inc" "${BPLIB_ROOT}/bpa/bi/inc"
  "${BPLIB_ROOT}/bpa/ct/inc" "${BPLIB_ROOT}/bpa/stor/inc"
  "${BPLIB_ROOT}/aa/arp/inc")
target_compile_features(bplib_tcp_cla PRIVATE c_std_99)
target_compile_options(bplib_tcp_cla PRIVATE -Wall -Wextra -Wpedantic)

if (NOT WIN32)
  add_executable(tcp_cla_regression tcp_cla_regression.c bplib_tcp_cla.c)
  add_executable(memory_regression memory_regression.c "${BPLIB_ROOT}/ci/mem/src/bplib_mem.c")
  add_executable(tcp_queue_regression tcp_queue_regression.c $<TARGET_OBJECTS:bplib_tcp_cla>)
  target_include_directories(tcp_queue_regression PRIVATE "${BPLIB_ROOT}/aa/nc/inc" "${BPLIB_ROOT}/aa/as/inc" "${BPLIB_ROOT}/bpa/pi/inc")
  if (CMAKE_SYSTEM_NAME STREQUAL "Linux")
    target_compile_definitions(tcp_queue_regression PRIVATE TEST_ALLOC_FAILURE)
    target_link_options(tcp_queue_regression PRIVATE -Wl,--wrap=malloc)
  endif()
  foreach(target tcp_cla_regression tcp_queue_regression memory_regression)
    target_include_directories(${target} PRIVATE $<TARGET_PROPERTY:bplib_tcp_cla,INCLUDE_DIRECTORIES>)
    target_compile_options(${target} PRIVATE -Wall -Wextra -Wpedantic)
    target_link_libraries(${target} PRIVATE pthread)
    add_test(NAME ${target} COMMAND ${target})
    set_tests_properties(${target} PROPERTIES TIMEOUT 30)
  endforeach()
endif()

# Compile the actual BPNode task/sink against this checkout's generated cFS
# headers when available. Framework and decoder boundaries are stubbed in tests.
set(CFS_BUILD "${CMAKE_CURRENT_LIST_DIR}/../cfs-build" CACHE PATH "Configured cFS build for BPNode regressions")
set(BPNODE_FLAGS "${CFS_BUILD}/native/default/apps/bpnode/CMakeFiles/bpnode.dir/flags.make")
if (NOT WIN32 AND EXISTS "${BPNODE_FLAGS}")
  file(STRINGS "${BPNODE_FLAGS}" BPNODE_INCLUDES REGEX "^C_INCLUDES =")
  string(REPLACE "C_INCLUDES = " "" BPNODE_INCLUDES "${BPNODE_INCLUDES}")
  separate_arguments(BPNODE_INCLUDES UNIX_COMMAND "${BPNODE_INCLUDES}")
  add_executable(bpnode_ingress_regression bpnode_ingress_regression.c ../bpnode/fsw/src/bpnode_cla_in.c
    ../bpnode/fsw/fwp/fwp_adup.c)
  if(BPNODE_ENABLE_EPP OR BPNODE_ENABLE_SPP)
    target_sources(bpnode_ingress_regression PRIVATE ../bpnode/fsw/src/bpnode_epp.c)
    target_include_directories(bpnode_ingress_regression PRIVATE "${CMAKE_CURRENT_LIST_DIR}")
    target_compile_definitions(bpnode_ingress_regression PRIVATE BPNODE_ENABLE_EPP)
    if(BPNODE_ENABLE_SPP)
      target_compile_definitions(bpnode_ingress_regression PRIVATE BPNODE_ENABLE_SPP)
      target_sources(bpnode_ingress_regression PRIVATE bplib_epp_cla.c)
      target_link_libraries(bpnode_ingress_regression PRIVATE bplib_spp_cla)
    else()
      target_link_libraries(bpnode_ingress_regression PRIVATE bplib_epp_cla)
    endif()
  endif()
  add_executable(video_sink_regression video_sink_regression.c ../bpnode/fsw/src/bpnode_video_sink.c)
  add_executable(demo_scheduler_regression demo_scheduler_regression.c)
  target_include_directories(demo_scheduler_regression PRIVATE "${CMAKE_CURRENT_LIST_DIR}" "${BPLIB_ROOT}/bpa/ct/src")
  add_executable(demo_delivery_regression demo_delivery_regression.c)
  target_compile_definitions(demo_delivery_regression PRIVATE BPNODE_LTP_OVERLAP_SYNC)
  # Keep the demo task table relocatable and separate from test constants for section GC.
  target_compile_options(demo_delivery_regression PRIVATE $<$<C_COMPILER_ID:GNU>:-fPIC>)
  target_link_libraries(demo_delivery_regression PRIVATE z pthread)
  target_link_options(demo_delivery_regression PRIVATE -Wl,--wrap=fsync -Wl,--wrap=fdatasync -Wl,--wrap=fopen -Wl,--wrap=pthread_create)
  target_include_directories(demo_delivery_regression PRIVATE "${CMAKE_CURRENT_LIST_DIR}" "${BPLIB_ROOT}/bpa/ct/src")
  add_executable(custody_db_regression custody_db_regression.c
    "${BPLIB_ROOT}/bpa/ct/src/bplib_ct_db.c"
    "${BPLIB_ROOT}/ci/rbt/src/bplib_rbt_api.c"
    "${BPLIB_ROOT}/ci/rbt/src/bplib_rbt_impl.c")
  target_include_directories(custody_db_regression PRIVATE "${BPLIB_ROOT}/bpa/ct/src" "${BPLIB_ROOT}/ci/rbt/src")
  add_executable(custody_admission_regression custody_admission_regression.c
    "${BPLIB_ROOT}/bpa/ct/src/bplib_ct.c" "${BPLIB_ROOT}/bpa/ct/src/bplib_ct_db.c"
    "${BPLIB_ROOT}/ci/rbt/src/bplib_rbt_api.c" "${BPLIB_ROOT}/ci/rbt/src/bplib_rbt_impl.c")
  target_include_directories(custody_admission_regression PRIVATE "${BPLIB_ROOT}/bpa/ct/src" "${BPLIB_ROOT}/ci/rbt/src")
  add_executable(custody_regression custody_regression.c "${BPLIB_ROOT}/bpa/ct/src/bplib_ct.c")
  target_include_directories(custody_regression PRIVATE "${BPLIB_ROOT}/bpa/ct/src")
  target_compile_definitions(video_sink_regression PRIVATE BPNODE_VIDEO_SINK_ENABLE)
  set(ltp_reply_test)
  if(BPNODE_ENABLE_LTP)
    add_executable(ltp_reply_regression ltp_reply_regression.c)
    target_include_directories(ltp_reply_regression PRIVATE "${CMAKE_CURRENT_LIST_DIR}")
    target_compile_definitions(ltp_reply_regression PRIVATE BPNODE_ENABLE_LTP)
    set(ltp_reply_test ltp_reply_regression)
  endif()
  foreach(target ${ltp_reply_test} bpnode_ingress_regression video_sink_regression custody_regression custody_db_regression custody_admission_regression demo_delivery_regression demo_scheduler_regression)
    target_compile_options(${target} PRIVATE ${BPNODE_INCLUDES} -ffunction-sections -fdata-sections)
    target_link_options(${target} PRIVATE -Wl,--gc-sections)
    target_link_libraries(${target} PRIVATE pthread)
    add_test(NAME ${target} COMMAND ${target})
    set_tests_properties(${target} PROPERTIES TIMEOUT 10)
  endforeach()
endif()

# Decode the extension-array boundary using the real decoder and QCBOR.
if (NOT WIN32)
  add_executable(cbor_bounds_regression cbor_bounds_regression.c
    "${BPLIB_ROOT}/ci/cbor/src/bplib_cbor_decode_canonical.c")
  target_include_directories(cbor_bounds_regression PRIVATE
    $<TARGET_PROPERTY:bplib_tcp_cla,INCLUDE_DIRECTORIES>
    "${BPLIB_ROOT}/ci/cbor/src" "${BPLIB_ROOT}/ci/cbor/inc"
    "${BPLIB_ROOT}/ci/pl/inc" "${BPLIB_ROOT}/version/inc" "${BPLIB_ROOT}/aa/nc/inc"
    "${BPLIB_ROOT}/aa/as/inc" "${BPLIB_ROOT}/aa/fwp/inc"
    "${BPLIB_ROOT}/bpa/pi/inc" "${BPLIB_ROOT}/bpa/ebp/inc"
    "${BPLIB_ROOT}/bpa/pdb/inc" "${BSL_ROOT}/testroot/usr/include")
  target_link_directories(cbor_bounds_regression PRIVATE "${BSL_ROOT}/testroot/usr/lib/x86_64-linux-gnu")
  target_link_libraries(cbor_bounds_regression PRIVATE qcbor::qcbor)
  target_compile_options(cbor_bounds_regression PRIVATE -Wall -Wextra -Wpedantic)
  add_test(NAME cbor_bounds_regression COMMAND cbor_bounds_regression)
  set_tests_properties(cbor_bounds_regression PROPERTIES TIMEOUT 10)
endif()

if (NOT WIN32)
  add_executable(storage_init_regression storage_init_regression.c
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor_sql.c")
  target_include_directories(storage_init_regression PRIVATE
    $<TARGET_PROPERTY:cbor_bounds_regression,INCLUDE_DIRECTORIES>)
  target_compile_options(storage_init_regression PRIVATE -Wall -Wextra -Wpedantic -ffunction-sections -fdata-sections)
  target_link_options(storage_init_regression PRIVATE -Wl,--gc-sections)
  target_link_libraries(storage_init_regression PRIVATE sqlite3 pthread)
  add_test(NAME storage_init_regression COMMAND storage_init_regression)
  set_tests_properties(storage_init_regression PROPERTIES TIMEOUT 10)
endif()

if (NOT WIN32)
  add_executable(storage_commit_regression storage_commit_regression.c
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor.c"
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor_sql.c"
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor_sql_store.c")
  target_include_directories(storage_commit_regression PRIVATE
    $<TARGET_PROPERTY:cbor_bounds_regression,INCLUDE_DIRECTORIES>
    "${BPLIB_ROOT}/bpa/stor/src" "${BPLIB_ROOT}/bpa/ct/src")
  target_compile_definitions(storage_commit_regression PRIVATE BPLIB_STOR_INSERTBATCHSIZE=2 BPLIB_STOR_HOST_GROUPS=1)
  target_compile_options(storage_commit_regression PRIVATE -Wall -Wextra -Wpedantic -ffunction-sections -fdata-sections)
  target_link_options(storage_commit_regression PRIVATE -Wl,--gc-sections)
  target_link_libraries(storage_commit_regression PRIVATE sqlite3 pthread)
  add_test(NAME storage_commit_regression COMMAND storage_commit_regression)
  add_test(NAME storage_group_regression COMMAND storage_commit_regression groups)
  set_tests_properties(storage_group_regression storage_commit_regression PROPERTIES TIMEOUT 10)
endif()

if (NOT WIN32)
  add_executable(sql_ownership_regression sql_ownership_regression.c
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor_sql.c"
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor_sql_load.c"
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor_loadbatch.c")
  target_include_directories(sql_ownership_regression PRIVATE
    $<TARGET_PROPERTY:storage_commit_regression,INCLUDE_DIRECTORIES>)
  target_compile_options(sql_ownership_regression PRIVATE -Wall -Wextra -Wpedantic -ffunction-sections -fdata-sections)
  target_link_options(sql_ownership_regression PRIVATE -Wl,--gc-sections)
  target_link_libraries(sql_ownership_regression PRIVATE sqlite3 pthread)
  add_test(NAME sql_ownership_regression COMMAND sql_ownership_regression)
  set_tests_properties(sql_ownership_regression PROPERTIES TIMEOUT 20)
endif()

if (NOT WIN32)
  add_executable(custody_parallel_regression custody_parallel_regression.c
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor_sql.c"
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor_sql_cust.c")
  target_include_directories(custody_parallel_regression PRIVATE
    $<TARGET_PROPERTY:storage_commit_regression,INCLUDE_DIRECTORIES>)
  target_compile_options(custody_parallel_regression PRIVATE -Wall -Wextra -Wpedantic -ffunction-sections -fdata-sections)
  target_link_options(custody_parallel_regression PRIVATE -Wl,--gc-sections)
  target_link_libraries(custody_parallel_regression PRIVATE sqlite3 pthread)
  add_test(NAME custody_parallel_regression COMMAND custody_parallel_regression)
  set_tests_properties(custody_parallel_regression PROPERTIES TIMEOUT 20)
endif()

if (NOT WIN32)
  add_executable(storage_binding_regression storage_binding_regression.c
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor_sql_store.c")
  target_include_directories(storage_binding_regression PRIVATE
    $<TARGET_PROPERTY:storage_commit_regression,INCLUDE_DIRECTORIES>)
  target_compile_options(storage_binding_regression PRIVATE -Wall -Wextra -Wpedantic -ffunction-sections -fdata-sections)
  target_link_options(storage_binding_regression PRIVATE -Wl,--gc-sections)
  target_link_libraries(storage_binding_regression PRIVATE sqlite3)
  add_test(NAME storage_binding_regression COMMAND storage_binding_regression)
  set_tests_properties(storage_binding_regression PROPERTIES TIMEOUT 10)
endif()

if (NOT WIN32)
  add_executable(storage_parallel_regression storage_parallel_regression.c
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor_sql.c"
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor_sql_store.c")
  target_include_directories(storage_parallel_regression PRIVATE
    $<TARGET_PROPERTY:storage_commit_regression,INCLUDE_DIRECTORIES>)
  target_compile_options(storage_parallel_regression PRIVATE -Wall -Wextra -Wpedantic -ffunction-sections -fdata-sections)
  target_link_options(storage_parallel_regression PRIVATE -Wl,--gc-sections)
  target_link_libraries(storage_parallel_regression PRIVATE sqlite3 pthread)
  add_test(NAME storage_parallel_regression COMMAND storage_parallel_regression)
  set_tests_properties(storage_parallel_regression PROPERTIES TIMEOUT 20)
endif()

if (NOT WIN32)
  add_executable(storage_error_regression storage_error_regression.c
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor_loadbatch.c"
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor.c"
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor_sql.c"
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor_sql_load.c"
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor_sql_cust.c"
    "${BPLIB_ROOT}/bpa/ct/src/bplib_ct_ccs.c")
  target_include_directories(storage_error_regression PRIVATE
    $<TARGET_PROPERTY:cbor_bounds_regression,INCLUDE_DIRECTORIES>
    "${BPLIB_ROOT}/bpa/stor/src" "${BPLIB_ROOT}/bpa/ct/src")
  target_compile_options(storage_error_regression PRIVATE -Wall -Wextra -Wpedantic -ffunction-sections -fdata-sections)
  target_link_options(storage_error_regression PRIVATE -Wl,--gc-sections -Wl,--wrap=malloc)
  target_link_libraries(storage_error_regression PRIVATE sqlite3 pthread)
  foreach(mode active_release discard_expired discard_egressed mark_egress custody_update load custody_queue lookup ccs_ranges ccs_groups refusal_retry retry_timer)
    add_test(NAME storage_error_${mode}_regression COMMAND storage_error_regression ${mode})
    set_tests_properties(storage_error_${mode}_regression PROPERTIES TIMEOUT 10)
  endforeach()
endif()

# Endpoint wire security, shared by host tools and the optional cFS demo.
if (NOT WIN32)
  add_library(bplib_bsl_security SHARED bplib_bsl_security.c)
  # Both CLAs authenticate whole custody bundles before transport framing.
  if(BPNODE_ENABLE_LTP)
    target_compile_definitions(bplib_bsl_security PRIVATE BPNODE_ENABLE_LTP)
  endif()
  if(BPNODE_ENABLE_EPP)
    target_compile_definitions(bplib_bsl_security PRIVATE BPNODE_ENABLE_EPP)
  endif()
  target_include_directories(bplib_bsl_security PRIVATE $<TARGET_PROPERTY:bpsec_bplib_smoke,INCLUDE_DIRECTORIES>)
  target_link_directories(bplib_bsl_security PRIVATE "${BSL_BUILD}/src" "${BSL_ROOT}/testroot/usr/lib/x86_64-linux-gnu")
  target_link_libraries(bplib_bsl_security PRIVATE bsl_mock_bpa bsl_default_sc bsl_crypto bsl_dynamic bsl_front qcbor::qcbor pthread)
  target_compile_options(bplib_bsl_security PRIVATE -Wall -Wextra)
  if(BPNODE_ENABLE_LTP)
    add_executable(flow_policy_test flow_policy_test.c)
    target_compile_definitions(flow_policy_test PRIVATE BPNODE_ENABLE_LTP)
    target_link_libraries(flow_policy_test PRIVATE bplib_bsl_security)
    add_test(NAME flow_policy COMMAND flow_policy_test)
  endif()
  if(BPNODE_ENABLE_LTP AND BPNODE_ENABLE_EPP AND CMAKE_SYSTEM_NAME STREQUAL "Linux")
    add_executable(mixed_cla_peer EXCLUDE_FROM_ALL mixed_cla_peer.c bplib_tcp_cla.c)
    target_include_directories(mixed_cla_peer PRIVATE $<TARGET_PROPERTY:tcpclv4_chain_smoke,INCLUDE_DIRECTORIES>)
    target_compile_options(mixed_cla_peer PRIVATE -Wall -Wextra -Wpedantic)
    target_link_libraries(mixed_cla_peer PRIVATE bplib_bsl_security bplib_ltp_cla bplib_epp_cla pthread)
  endif()
  set_target_properties(bplib_bsl_security PROPERTIES C_STANDARD 99 C_STANDARD_REQUIRED YES BUILD_RPATH "${BSL_BUILD}/src;${BSL_ROOT}/testroot/usr/lib/x86_64-linux-gnu")
  if (CMAKE_SYSTEM_NAME STREQUAL "Linux")
    find_package(OpenSSL 3.0 REQUIRED COMPONENTS Crypto)
    add_executable(bsl_boundary_test bsl_boundary_test.c bplib_bsl_adapter.c bplib_bsl_security.c)
    target_include_directories(bsl_boundary_test PRIVATE $<TARGET_PROPERTY:bplib_bsl_security,INCLUDE_DIRECTORIES>)
    target_link_directories(bsl_boundary_test PRIVATE $<TARGET_PROPERTY:bplib_bsl_security,LINK_DIRECTORIES>)
    target_link_libraries(bsl_boundary_test PRIVATE $<TARGET_PROPERTY:bplib_bsl_security,LINK_LIBRARIES> OpenSSL::Crypto)
    target_compile_options(bsl_boundary_test PRIVATE -UNDEBUG)
    set_target_properties(bsl_boundary_test PROPERTIES C_STANDARD 99 C_STANDARD_REQUIRED YES)
    foreach(symbol MockBPA_KeyStore_AddKey BSL_API_RegisterSecurityContext BSL_calloc BSL_Data_CopyFrom
                   MockBPA_CreateBlock MockBPA_RemoveBlock mock_bpa_ctr_encode pthread_mutex_lock)
      target_link_options(bsl_boundary_test PRIVATE "LINKER:--wrap=${symbol}")
    endforeach()
    add_test(NAME bsl_boundary COMMAND bsl_boundary_test)
    set_tests_properties(bsl_boundary PROPERTIES TIMEOUT 20)
  endif()
  if (Python3_Interpreter_FOUND)
    set(HDTN_SOURCE_ROOT "" CACHE PATH "NASA HDTN checkout containing a BPSec-enabled hdtn-one-process build")
    set(HDTN_CUSTODY_BUILD "" CACHE PATH "Installed native five-node cFS mission")
    if (HDTN_SOURCE_ROOT)
      add_test(NAME hdtn_ground_interop
        COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_LIST_DIR}/../demo/test_hdtn_ground.py"
          --hdtn-root "${HDTN_SOURCE_ROOT}" --library "$<TARGET_FILE:bplib_bsl_security>")
      set_tests_properties(hdtn_ground_interop PROPERTIES RUN_SERIAL TRUE TIMEOUT 360 LABELS interoperability)
      # The native custody test also needs the installed five-node cFS mission.
      get_filename_component(_native_lab_dir "${CFS_BUILD}" DIRECTORY)
      if (HDTN_CUSTODY_BUILD)
        set(_native_lab_dir "${HDTN_CUSTODY_BUILD}")
      endif()
      if (HDTN_CUSTODY_BUILD OR EXISTS "${_native_lab_dir}/mission/bpnode_platform_cfg.h")
        add_test(NAME hdtn_native_six_block_custody
          COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_LIST_DIR}/../demo/test_hdtn_custody.py"
            --hdtn-root "${HDTN_SOURCE_ROOT}" --build-dir "${_native_lab_dir}")
        set_tests_properties(hdtn_native_six_block_custody PROPERTIES RUN_SERIAL TRUE TIMEOUT 600 LABELS interoperability)
      endif()
    endif()
    # Keep the pinned NASA comparison independent of the extended build.
    # Use RUN_SERIAL because both HDTN binaries bind the same local services.
    set(HDTN_CCS_ROOT "" CACHE PATH "HDTN checkout with the CCSDS relay patch")
    set(HDTN_RUST_ROOT "" CACHE PATH "Rust peer checkout with debug lab_bpsec")
    if (HDTN_CCS_ROOT)
      set(_native_script "${CMAKE_CURRENT_LIST_DIR}/../demo/test_hdtn_native.py")
      add_test(NAME hdtn_ccs_controls COMMAND "${Python3_EXECUTABLE}" "${_native_script}" "${HDTN_CCS_ROOT}")
      set(_hdtn_tests hdtn_ccs_controls)
      if (HDTN_CUSTODY_BUILD)
        add_test(NAME hdtn_ccs_c COMMAND "${Python3_EXECUTABLE}" "${_native_script}"
          "${HDTN_CCS_ROOT}" --build "${HDTN_CUSTODY_BUILD}")
        add_test(NAME hdtn_ccs_c_appended COMMAND "${Python3_EXECUTABLE}" "${_native_script}"
          "${HDTN_CCS_ROOT}" --build "${HDTN_CUSTODY_BUILD}" --append-tag)
        list(APPEND _hdtn_tests hdtn_ccs_c hdtn_ccs_c_appended)
      endif()
      if (HDTN_RUST_ROOT)
        add_test(NAME hdtn_standard_endpoints COMMAND "${Python3_EXECUTABLE}"
          "${CMAKE_CURRENT_LIST_DIR}/../demo/test_hdtn_profiles.py" "${HDTN_CCS_ROOT}"
          "$<TARGET_FILE:bplib_bsl_security>" "${HDTN_RUST_ROOT}/target/debug/examples/lab_bpsec")
        list(APPEND _hdtn_tests hdtn_standard_endpoints)
        if (HDTN_CUSTODY_BUILD)
          foreach(role IN ITEMS upstream downstream)
            set(_opts "")
            if (role STREQUAL "upstream")
              set(_opts --rust-upstream)
            endif()
            add_test(NAME hdtn_ccs_rust_${role} COMMAND "${Python3_EXECUTABLE}" "${_native_script}"
              "${HDTN_CCS_ROOT}" --build "${HDTN_CUSTODY_BUILD}" --rust "${HDTN_RUST_ROOT}" ${_opts})
            add_test(NAME hdtn_ccs_rust_${role}_appended COMMAND "${Python3_EXECUTABLE}" "${_native_script}"
              "${HDTN_CCS_ROOT}" --build "${HDTN_CUSTODY_BUILD}" --rust "${HDTN_RUST_ROOT}" ${_opts} --append-tag)
            list(APPEND _hdtn_tests hdtn_ccs_rust_${role} hdtn_ccs_rust_${role}_appended)
          endforeach()
        endif()
      endif()
      set_tests_properties(${_hdtn_tests} PROPERTIES RUN_SERIAL TRUE TIMEOUT 360 LABELS interoperability)
    endif()
    # The same BSL transforms protect direct EPP and reassembled LTP.
    # Keep the existing test name for downstream CI filters.
    if(BPNODE_ENABLE_EPP OR BPNODE_ENABLE_LTP)
      add_test(NAME epp_custody_regression
        COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_LIST_DIR}/../demo/test_epp_custody.py" "$<TARGET_FILE:bplib_bsl_security>")
      set_tests_properties(epp_custody_regression PROPERTIES TIMEOUT 30 ENVIRONMENT "PYTHONDONTWRITEBYTECODE=1")
    endif()
    add_test(NAME endpoint_security_regression
      COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_LIST_DIR}/../demo/test_security.py" "$<TARGET_FILE:bplib_bsl_security>")
    set_tests_properties(endpoint_security_regression PROPERTIES TIMEOUT 60 ENVIRONMENT "PYTHONDONTWRITEBYTECODE=1")
  endif()
endif()

if (NOT WIN32)
  add_executable(storage_recovery_regression storage_recovery_regression.c
    "${BPLIB_ROOT}/bpa/ct/src/bplib_ct_ccs.c"
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor.c"
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor_sql.c"
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor_sql_store.c"
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor_sql_load.c"
    "${BPLIB_ROOT}/bpa/stor/src/bplib_stor_sql_cust.c"
    "${BPLIB_ROOT}/ci/mem/src/bplib_mem.c"
    "${BPLIB_ROOT}/ci/eid/src/bplib_eid.c"
    "${BPLIB_ROOT}/ci/crc/src/bplib_crc.c"
    "${BPLIB_ROOT}/ci/cbor/src/bplib_cbor_decode_bundle.c"
    "${BPLIB_ROOT}/ci/cbor/src/bplib_cbor_decode_primary.c"
    "${BPLIB_ROOT}/ci/cbor/src/bplib_cbor_decode_canonical.c"
    "${BPLIB_ROOT}/ci/cbor/src/bplib_cbor_decode_types.c"
    "${BPLIB_ROOT}/ci/cbor/src/bplib_cbor_crc.c"
    "${BPLIB_ROOT}/ci/cbor/src/bplib_cbor_encode_bundle.c"
    "${BPLIB_ROOT}/ci/cbor/src/bplib_cbor_encode_primary.c"
    "${BPLIB_ROOT}/ci/cbor/src/bplib_cbor_encode_extension.c"
    "${BPLIB_ROOT}/ci/cbor/src/bplib_cbor_encode_payload.c"
    "${BPLIB_ROOT}/ci/cbor/src/bplib_cbor_encode_types.c")
  target_include_directories(storage_recovery_regression PRIVATE
    $<TARGET_PROPERTY:cbor_bounds_regression,INCLUDE_DIRECTORIES>
    "${BPLIB_ROOT}/bpa/stor/src" "${BPLIB_ROOT}/bpa/ct/src" "${BPLIB_ROOT}/ci/crc/src")
  target_compile_options(storage_recovery_regression PRIVATE -Wall -Wextra -Wpedantic -ffunction-sections -fdata-sections)
  target_link_options(storage_recovery_regression PRIVATE -Wl,--gc-sections)
  target_link_libraries(storage_recovery_regression PRIVATE sqlite3 pthread qcbor::qcbor)
  target_link_directories(storage_recovery_regression PRIVATE "${BSL_ROOT}/testroot/usr/lib/x86_64-linux-gnu")
  foreach(mode recovery durability constructed ccs_parse ccs_sender)
    add_test(NAME storage_${mode}_regression COMMAND storage_recovery_regression ${mode})
    set_tests_properties(storage_${mode}_regression PROPERTIES TIMEOUT 20)
  endforeach()
endif()

if (NOT WIN32)
  add_executable(crc_regression crc_regression.c "${BPLIB_ROOT}/ci/crc/src/bplib_crc.c")
  target_include_directories(crc_regression PRIVATE $<TARGET_PROPERTY:bplib_tcp_cla,INCLUDE_DIRECTORIES>)
  target_compile_options(crc_regression PRIVATE -Wall -Wextra -Wpedantic -Werror=cast-function-type)
  add_test(NAME crc_regression COMMAND crc_regression)
  set_tests_properties(crc_regression PROPERTIES TIMEOUT 20)
endif()
