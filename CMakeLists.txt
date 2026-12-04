cmake_minimum_required(VERSION 3.20)
# The version lives in the VERSION file (read by tools/make_rpm.sh and the CI workflow too)
file(STRINGS ${CMAKE_SOURCE_DIR}/VERSION _version LIMIT_COUNT 1)
set_property(DIRECTORY APPEND PROPERTY CMAKE_CONFIGURE_DEPENDS VERSION)  # else a bump leaves the old number in the installed package
project(Hou_CyclesDelegate VERSION ${_version} LANGUAGES CXX)

# Houdini install to build against (>= 21) and the Cycles build produced by tools/configure_cycles.sh
set(HOUDINI_ROOT "" CACHE PATH "Houdini install (HFS)")
set(CYCLES_SRC_DIR "${CMAKE_SOURCE_DIR}/third_party/cycles-v4.4.0" CACHE PATH "Cycles source")
set(CYCLES_BUILD_DIR "" CACHE PATH "Cycles build dir (contains lib/libcycles_*.a)")
set(CYCLES_KERNEL_DIR "${CMAKE_SOURCE_DIR}/build/cycles-kernels/src/kernel" CACHE PATH "GPU kernels of tools/build_gpu_kernels.sh (*.zst); without them the plugin is CPU only")
if(NOT HOUDINI_ROOT OR NOT CYCLES_BUILD_DIR)
  message(FATAL_ERROR "Set -DHOUDINI_ROOT=<HFS> and -DCYCLES_BUILD_DIR=<cycles build>")
endif()

get_filename_component(_hfs_name ${HOUDINI_ROOT} NAME)
set(SHIM "${CMAKE_SOURCE_DIR}/build/shim-${_hfs_name}")
set(HFS_INC ${HOUDINI_ROOT}/toolkit/include)
set(HFS_LIB ${HOUDINI_ROOT}/dsolib)

file(STRINGS ${HFS_INC}/pxr/pxr.h _pxr_minor REGEX "define PXR_MINOR_VERSION")
string(REGEX MATCH "[0-9]+" PXR_MINOR "${_pxr_minor}")
message(STATUS "Houdini: ${HOUDINI_ROOT} (USD 0.${PXR_MINOR})")

file(GLOB _py_inc LIST_DIRECTORIES true ${HFS_INC}/python3.*)
list(GET _py_inc 0 HFS_PYTHON_INC)  # Houdini 21: python3.11, 22: python3.13

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
set(CMAKE_CXX_VISIBILITY_PRESET hidden)
set(CMAKE_VISIBILITY_INLINES_HIDDEN ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()
# Host code flags, as in tools/configure_cycles.sh (override with -DHOU_CYCLES_CPU_FLAGS="-O3;-march=native" for this machine only)
set(HOU_CYCLES_CPU_FLAGS "-O3;-march=x86-64-v3;-mtune=native" CACHE STRING "Optimisation flags of the delegate's own code")
add_compile_options(${HOU_CYCLES_CPU_FLAGS})

# OSL (docs/osl.md): whatever the core was configured with. The definition changes struct layouts, so it has to match.
load_cache(${CYCLES_BUILD_DIR} READ_WITH_PREFIX _core_ WITH_CYCLES_DEVICE_OPTIX WITH_CYCLES_OSL OSL_ROOT_DIR)
set(_osl_defs)
set(_osl_inc)
set(_osl_libs)
if(_core_WITH_CYCLES_OSL)
  set(_osl_defs WITH_OSL)
  set(_osl_inc ${_core_OSL_ROOT_DIR}/include)
  set(LLVM_DIR_17 "${CMAKE_SOURCE_DIR}/third_party/llvm-17.0.6" CACHE PATH "LLVM of tools/build_osl.sh")
  execute_process(COMMAND ${LLVM_DIR_17}/bin/llvm-config --link-static --libnames OUTPUT_VARIABLE _llvm_names
    ERROR_QUIET OUTPUT_STRIP_TRAILING_WHITESPACE COMMAND_ERROR_IS_FATAL ANY)
  separate_arguments(_llvm_names)
  list(TRANSFORM _llvm_names PREPEND ${LLVM_DIR_17}/lib/)
  file(GLOB _clang_libs ${LLVM_DIR_17}/lib/libclang[A-Z]*.a)
  foreach(l oslcomp oslexec oslquery oslnoise)
    list(APPEND _osl_libs ${_core_OSL_ROOT_DIR}/lib/lib${l}.a)
  endforeach()
  # All static and inside the plugin's --start-group: --exclude-libs keeps LLVM and OSL private, as with the rest of the core
  list(APPEND _osl_libs ${CYCLES_BUILD_DIR}/lib/libcycles_kernel_osl.a ${_clang_libs} ${_llvm_names} ${_core_OSL_ROOT_DIR}/lib/libtinfo.a)
endif()

set(PLUGIN hdHouCycles)
add_library(${PLUGIN} MODULE
  src/delegate/camera.cpp
  src/delegate/curves.cpp
  src/delegate/cyclesNodes.cpp
  src/delegate/field.cpp
  src/delegate/implicit.cpp
  src/delegate/instancer.cpp
  src/delegate/instancing.cpp
  src/delegate/light.cpp
  src/delegate/material.cpp
  src/delegate/mtlxGraph.cpp
  src/delegate/mesh.cpp
  src/delegate/meshObject.cpp
  src/delegate/motion.cpp
  src/delegate/nurbs.cpp
  src/delegate/objectDefaults.cpp
  src/delegate/objectProps.cpp
  src/delegate/objectSet.cpp
  src/delegate/oslShader.cpp
  src/delegate/aov.cpp
  src/delegate/outputDriver.cpp
  src/delegate/plugin.cpp
  src/delegate/points.cpp
  src/delegate/primvars.cpp
  src/delegate/subdRefine.cpp
  src/delegate/renderBuffer.cpp
  src/delegate/renderDelegate.cpp
  src/delegate/renderPass.cpp
  src/delegate/renderSettings.cpp
  src/delegate/session.cpp
  src/delegate/skyAtmosphere.cpp
  src/delegate/volume.cpp
  src/delegate/volumeSettings.cpp)
# RPATH to this Houdini's dsolib: not every pxr lib (e.g. hgi) is already loaded by husk/hython.
set_target_properties(${PLUGIN} PROPERTIES PREFIX "" BUILD_WITH_INSTALL_RPATH ON INSTALL_RPATH "${HFS_LIB}")

# Compile definitions must match the Cycles build (they change struct layouts).
target_compile_definitions(${PLUGIN} PRIVATE
  "CCL_NAMESPACE_BEGIN=namespace ccl {" "CCL_NAMESPACE_END=}"
  EMBREE_MAJOR_VERSION=3 HBOOST_ALL_NO_LIB
  WITH_EMBREE WITH_KERNEL_AVX2 WITH_KERNEL_SSE42 WITH_OCIO WITH_OPENIMAGEDENOISE
  WITH_OPENSUBDIV WITH_OPENVDB WITH_PUGIXML WITH_USD
  __TBB_show_deprecation_message_atomic_H __TBB_show_deprecation_message_task_H
  MFB_PACKAGE_NAME=${PLUGIN} MFB_ALT_PACKAGE_NAME=${PLUGIN} ${_osl_defs})
target_include_directories(${PLUGIN} PRIVATE src)
target_include_directories(${PLUGIN} SYSTEM PRIVATE
  ${CYCLES_SRC_DIR}/src ${CYCLES_SRC_DIR}/third_party/atomic ${CYCLES_SRC_DIR}/third_party/mikktspace ${_osl_inc}
  ${CYCLES_SRC_DIR}/third_party/sky/include
  ${SHIM}/include ${SHIM}/include/OpenEXR ${SHIM}/include/Imath ${HFS_INC}
  ${HFS_PYTHON_INC})
target_compile_options(${PLUGIN} PRIVATE -Wno-deprecated -Wno-deprecated-declarations)

set(_pxr hd hdsi hf hgi gf arch plug tf trace vt work sdf cameraUtil pxOsd usd usdGeom usdImaging)
set(_pxr_libs)
foreach(l ${_pxr})
  list(APPEND _pxr_libs ${HFS_LIB}/libpxr_${l}.so)
endforeach()

set(_cycles_libs)
foreach(l session scene graph bvh device kernel subd integrator util)
  list(APPEND _cycles_libs ${CYCLES_BUILD_DIR}/lib/libcycles_${l}.a)
endforeach()
foreach(l sky libc_compat)
  list(APPEND _cycles_libs ${CYCLES_BUILD_DIR}/lib/libextern_${l}.a)
endforeach()
# GPU device code: CUDA is loaded at run time through cuew (absent from a CYCLES_GPU=off core)
if(EXISTS ${CYCLES_BUILD_DIR}/lib/libextern_cuew.a)
  list(APPEND _cycles_libs ${CYCLES_BUILD_DIR}/lib/libextern_cuew.a)
endif()
list(APPEND _cycles_libs ${_osl_libs})
set(_deps OpenImageIO OpenImageIO_Util OpenColorIO OpenImageDenoise embree3 openvdb_sesi tbb osdCPU MaterialXCore MaterialXFormat
  OpenEXR OpenEXRCore Imath Iex IlmThread jpeg png tiff z zstd)
if(_core_WITH_CYCLES_OSL)
  list(APPEND _deps hboost_thread hboost_system MaterialXGenShader MaterialXGenOsl)
endif()
set(_dep_libs)
foreach(l ${_deps})
  find_library(_lib_${l} NAMES ${l} ${l}_sidefx PATHS ${SHIM}/lib ${HFS_LIB} NO_DEFAULT_PATH REQUIRED)
  list(APPEND _dep_libs ${_lib_${l}})
endforeach()

target_link_libraries(${PLUGIN} PRIVATE
  ${_pxr_libs}
  -Wl,--start-group ${_cycles_libs} -Wl,--end-group
  ${_dep_libs} ${CMAKE_DL_LIBS} pthread)
# Keep Cycles' static code and its symbols private to this plugin (Houdini loads its own copies of OIIO, TBB...).
target_link_options(${PLUGIN} PRIVATE -Wl,--exclude-libs,ALL -Wl,-Bsymbolic -Wl,--disable-new-dtags)  # DT_RPATH is inherited by transitive deps (OIDN core)

# Houdini package layout: <prefix>/houdini/{dso/usd_plugins, packages, UsdRenderers.json}
set(DSO_DIR houdini/dso/usd_plugins)
install(TARGETS ${PLUGIN} LIBRARY DESTINATION ${DSO_DIR})

# HDK helper (M5: HoudiniFieldAsset, volumes of Houdini geometry): the HDK headers need Houdini's own compile flags, so it is its own module
# that the delegate loads with dlopen. The flags are what `hcustom -c` prints for this Houdini; without them the module is skipped.
execute_process(COMMAND bash -c "cd ${HOUDINI_ROOT} && source ./houdini_setup >/dev/null 2>&1 && hcustom -c"
  OUTPUT_VARIABLE _hdk_flags RESULT_VARIABLE _hdk_status OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
if(_hdk_status EQUAL 0 AND _hdk_flags)
  separate_arguments(_hdk_flags UNIX_COMMAND "${_hdk_flags}")
  set(_hdk_keep)
  foreach(f ${_hdk_flags})
    if(NOT f MATCHES "^(-c|-Wall|-W|-isystem|-Wno-.*|-Wunused|-Wdeprecated-declarations|-O3)$" AND NOT f MATCHES "^/opt/")
      list(APPEND _hdk_keep "${f}")
    endif()
  endforeach()
  add_library(hdHouCyclesGeo MODULE src/hdk/houVolume.cpp)
  set_target_properties(hdHouCyclesGeo PROPERTIES PREFIX "" CXX_STANDARD_REQUIRED OFF CXX_EXTENSIONS OFF
    BUILD_WITH_INSTALL_RPATH ON INSTALL_RPATH "${HFS_LIB}")
  target_include_directories(hdHouCyclesGeo PRIVATE src)
  target_include_directories(hdHouCyclesGeo SYSTEM PRIVATE ${HFS_INC})
  target_compile_options(hdHouCyclesGeo PRIVATE ${_hdk_keep} -O2 -w)
  target_link_libraries(hdHouCyclesGeo PRIVATE ${HFS_LIB}/libHoudiniGEO.so ${HFS_LIB}/libHoudiniUT.so ${HFS_LIB}/libHoudiniUSD.so ${HFS_LIB}/libopenvdb_sesi.so)
  target_link_options(hdHouCyclesGeo PRIVATE -Wl,--disable-new-dtags)
  install(TARGETS hdHouCyclesGeo LIBRARY DESTINATION ${DSO_DIR})
  target_compile_definitions(${PLUGIN} PRIVATE HOU_CYCLES_HAS_GEO_HELPER=1)
endif()
install(FILES src/houdini/plugInfo.json DESTINATION ${DSO_DIR})
configure_file(src/houdini/resources/plugInfo.json.in ${CMAKE_BINARY_DIR}/plugInfo.json @ONLY)
install(FILES ${CMAKE_BINARY_DIR}/plugInfo.json DESTINATION ${DSO_DIR}/${PLUGIN}/resources)
install(FILES src/houdini/UsdRenderers.json DESTINATION houdini)
# GPU kernels: Cycles looks for them in <plugin resource path>/cycles/lib (see ccl::path_init in plugin.cpp)
# (looked for when installing: the kernels take long to build and may come after the plugin)
install(CODE "
  set(_dir \"\${CMAKE_INSTALL_PREFIX}/${DSO_DIR}/${PLUGIN}/cycles/lib\")
  file(REMOVE_RECURSE \"\${_dir}\")  # also what an earlier build with other kernels left
  file(GLOB _kernels \"${CYCLES_KERNEL_DIR}/*.zst\" \"${CYCLES_KERNEL_DIR}/BUILD_INFO.txt\")
  if(NOT \"${_core_WITH_CYCLES_DEVICE_OPTIX}\")
    list(FILTER _kernels EXCLUDE REGEX \"kernel_optix\")
  endif()
  if(_kernels)
    file(INSTALL \${_kernels} DESTINATION \"\${_dir}\")
  endif()
")
# OSL: the compiled node shaders and the headers a shader includes, in <plugin resource path>/cycles/shader (ccl::path_get("shader"))
if(_core_WITH_CYCLES_OSL)
  file(GLOB _osl_headers ${CYCLES_SRC_DIR}/src/kernel/osl/shaders/*.h ${_core_OSL_ROOT_DIR}/share/OSL/shaders/*.h)
  install(FILES ${_osl_headers} DESTINATION ${DSO_DIR}/${PLUGIN}/cycles/shader)
  install(DIRECTORY ${CYCLES_BUILD_DIR}/src/kernel/osl/shaders/ DESTINATION ${DSO_DIR}/${PLUGIN}/cycles/shader
    FILES_MATCHING PATTERN "*.oso" PATTERN "CMakeFiles" EXCLUDE)
endif()
# Render Settings UI: soho/parameters/HdHouCyclesPlugin_*.ds, generated by tools/gen_settings_ds.py
install(DIRECTORY src/houdini/soho DESTINATION houdini)
# Native Cycles shader VOPs (M4b): otls/HdHouCycles.hda is generated by tools/gen_cycles_nodes.sh, toolbar/ has the builder tool
install(DIRECTORY src/houdini/otls src/houdini/toolbar DESTINATION houdini)
# Help pages of the native nodes (Houdini wiki markup, generated by tools/make_cycles_help_pages.py; Houdini overlays $HOUDINI_PATH/help on its own help)
install(DIRECTORY docs/help/nodes docs/help/cycles docs/help/images DESTINATION houdini/help PATTERN "README.md" EXCLUDE)
configure_file(src/houdini/Hou_CyclesDelegate.json.in ${CMAKE_BINARY_DIR}/Hou_CyclesDelegate.json @ONLY)
install(FILES ${CMAKE_BINARY_DIR}/Hou_CyclesDelegate.json DESTINATION houdini/packages)

# Live-edit test bench (tests/run_live.sh): a ctypes module for hython, not part of the install.
add_library(hdHouCyclesBench MODULE EXCLUDE_FROM_ALL tests/live/bench.cpp)
set_target_properties(hdHouCyclesBench PROPERTIES PREFIX "" BUILD_WITH_INSTALL_RPATH ON INSTALL_RPATH "${HFS_LIB}")
target_compile_definitions(hdHouCyclesBench PRIVATE HBOOST_ALL_NO_LIB MFB_PACKAGE_NAME=hdHouCyclesBench MFB_ALT_PACKAGE_NAME=hdHouCyclesBench)
target_include_directories(hdHouCyclesBench SYSTEM PRIVATE ${SHIM}/include ${HFS_INC} ${HFS_PYTHON_INC})
target_compile_options(hdHouCyclesBench PRIVATE -Wno-deprecated -Wno-deprecated-declarations)
target_link_libraries(hdHouCyclesBench PRIVATE ${_pxr_libs} ${HFS_LIB}/libpxr_usdUtils.so ${HFS_LIB}/libpxr_cameraUtil.so)

# Dumps Cycles' shader node registry as JSON (tools/gen_cycles_nodes.sh); not part of the install.
add_executable(cyclesDumpNodes EXCLUDE_FROM_ALL tools/dump_cycles_nodes.cpp)
target_compile_definitions(cyclesDumpNodes PRIVATE
  "CCL_NAMESPACE_BEGIN=namespace ccl {" "CCL_NAMESPACE_END=}"
  EMBREE_MAJOR_VERSION=3 HBOOST_ALL_NO_LIB
  WITH_EMBREE WITH_KERNEL_AVX2 WITH_KERNEL_SSE42 WITH_OCIO WITH_OPENIMAGEDENOISE
  WITH_OPENSUBDIV WITH_OPENVDB WITH_PUGIXML WITH_USD ${_osl_defs}
  __TBB_show_deprecation_message_atomic_H __TBB_show_deprecation_message_task_H)
target_include_directories(cyclesDumpNodes SYSTEM PRIVATE
  ${CYCLES_SRC_DIR}/src ${CYCLES_SRC_DIR}/third_party/atomic ${CYCLES_SRC_DIR}/third_party/mikktspace ${_osl_inc}
  ${SHIM}/include ${SHIM}/include/OpenEXR ${SHIM}/include/Imath ${HFS_INC})
target_compile_options(cyclesDumpNodes PRIVATE -Wno-deprecated -Wno-deprecated-declarations)
set_target_properties(cyclesDumpNodes PROPERTIES BUILD_WITH_INSTALL_RPATH ON INSTALL_RPATH "${HFS_LIB}")
# shader_nodes.o registers the node types in static initialisers: nothing references it, so pull in the whole archive
target_link_libraries(cyclesDumpNodes PRIVATE
  -Wl,--whole-archive ${CYCLES_BUILD_DIR}/lib/libcycles_scene.a -Wl,--no-whole-archive
  -Wl,--start-group ${_cycles_libs} -Wl,--end-group ${_dep_libs} ${_pxr_libs} ${CMAKE_DL_LIBS} pthread)
