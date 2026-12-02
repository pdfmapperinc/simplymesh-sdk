cmake_minimum_required(VERSION 3.25)
project(assetopt VERSION 0.6.0 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_path(CGLTF_INCLUDE_DIR cgltf.h REQUIRED)
find_package(meshoptimizer CONFIG REQUIRED)
find_package(nlohmann_json CONFIG REQUIRED)
include(CTest)

file(READ "${CMAKE_CURRENT_SOURCE_DIR}/vcpkg.json" AO_DEPS)
string(JSON AO_VCPKG GET "${AO_DEPS}" builtin-baseline)
string(JSON AO_CGLTF GET "${AO_DEPS}" overrides 0 version)
string(JSON AO_MESHOPT GET "${AO_DEPS}" overrides 1 version)
string(JSON AO_JSON GET "${AO_DEPS}" overrides 2 version)
configure_file(cmake/build_info.hpp.in generated/assetopt/build_info.hpp @ONLY)

function(assetopt_warnings target)
  if(MSVC)
    target_compile_options(${target} PRIVATE /W4 /permissive- /utf-8 /EHsc)
  else()
    target_compile_options(${target} PRIVATE -Wall -Wextra -Wpedantic)
  endif()
endfunction()

add_library(assetopt_core STATIC
  sdk/src/scene/scene.cpp
  sdk/src/geometry/predicates.cpp
  sdk/src/geometry/intersections.cpp
  sdk/src/geometry/replay_index.cpp
  sdk/src/geometry/protection.cpp
  sdk/src/geometry/topology.cpp
  sdk/src/repair/repair.cpp
  sdk/src/io/glb.cpp
  sdk/src/quality/quality.cpp
)
if(MSVC)
  set_source_files_properties(sdk/src/geometry/predicates.cpp PROPERTIES COMPILE_OPTIONS "/fp:strict")
else()
  set_source_files_properties(sdk/src/geometry/predicates.cpp PROPERTIES COMPILE_OPTIONS "-fno-fast-math;-ffp-contract=off")
endif()
target_include_directories(assetopt_core PUBLIC sdk/include "${CMAKE_CURRENT_BINARY_DIR}/generated")
target_include_directories(assetopt_core SYSTEM PRIVATE "${CGLTF_INCLUDE_DIR}")
target_link_libraries(assetopt_core PUBLIC nlohmann_json::nlohmann_json)

add_library(assetopt_backend_cpu STATIC sdk/src/backends/cpu/simplify.cpp sdk/src/backends/cpu/guarded.cpp)
target_link_libraries(assetopt_backend_cpu PUBLIC assetopt_core PRIVATE meshoptimizer::meshoptimizer)

add_library(assetopt_application STATIC sdk/src/pipeline/job.cpp sdk/src/pipeline/diagnostics.cpp sdk/src/pipeline/visual.cpp sdk/src/pipeline/content_identity.cpp)
target_link_libraries(assetopt_application PUBLIC assetopt_core)
target_link_libraries(assetopt_application PRIVATE assetopt_backend_cpu)
if(WIN32)
  target_link_libraries(assetopt_application PRIVATE bcrypt)
elseif(NOT APPLE)
  find_package(OpenSSL REQUIRED COMPONENTS Crypto)
  target_link_libraries(assetopt_application PRIVATE OpenSSL::Crypto)
endif()

add_executable(assetopt_cli cli/main.cpp)
set_target_properties(assetopt_cli PROPERTIES OUTPUT_NAME assetopt)
target_link_libraries(assetopt_cli PRIVATE assetopt_application)

add_executable(assetopt_worker worker/main.cpp)
target_link_libraries(assetopt_worker PRIVATE assetopt_application)

foreach(target assetopt_core assetopt_backend_cpu assetopt_application assetopt_cli assetopt_worker)
  assetopt_warnings(${target})
endforeach()

install(TARGETS assetopt_cli assetopt_worker RUNTIME DESTINATION bin)

if(BUILD_TESTING)
  find_package(Python3 REQUIRED COMPONENTS Interpreter)
  add_executable(assetopt_tests tests/core.cpp)
  target_link_libraries(assetopt_tests PRIVATE assetopt_backend_cpu)
  assetopt_warnings(assetopt_tests)
  add_test(NAME core COMMAND assetopt_tests)
  add_executable(assetopt_replay_tests tests/replay_index.cpp)
  target_link_libraries(assetopt_replay_tests PRIVATE assetopt_backend_cpu)
  assetopt_warnings(assetopt_replay_tests)
  add_test(NAME v6_replay_index COMMAND assetopt_replay_tests)
  add_test(NAME v5_intersections COMMAND "${Python3_EXECUTABLE}"
    "${CMAKE_CURRENT_SOURCE_DIR}/tests/intersections_test.py" "$<TARGET_FILE:assetopt_cli>" "$<TARGET_FILE:assetopt_replay_tests>")
  add_test(NAME v3_topology_visual_contract COMMAND "${Python3_EXECUTABLE}"
    "${CMAKE_CURRENT_SOURCE_DIR}/tests/v3_regression.py"
    "$<TARGET_FILE:assetopt_cli>" "$<TARGET_FILE:assetopt_worker>")
  add_test(NAME v4_bounded_selection COMMAND "${Python3_EXECUTABLE}"
    "${CMAKE_CURRENT_SOURCE_DIR}/tests/v4_selection.py"
    "$<TARGET_FILE:assetopt_cli>" "$<TARGET_FILE:assetopt_worker>")
  add_test(NAME cli_roundtrip_lods COMMAND "${Python3_EXECUTABLE}"
    "${CMAKE_CURRENT_SOURCE_DIR}/tests/cli_test.py"
    "$<TARGET_FILE:assetopt_cli>" "$<TARGET_FILE:assetopt_worker>")
endif()
