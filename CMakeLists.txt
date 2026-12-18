cmake_minimum_required(VERSION 3.24)
project(ToDoTaskManager VERSION 1.0.1 LANGUAGES CXX RC)

option(TTM_FORMAL_RELEASE "Build the formal release version" OFF)
if(TTM_FORMAL_RELEASE)
    set(TTM_VERSION "${PROJECT_VERSION}")
    set(TTM_VERSION_REVISION 0)
    set(TTM_VERSION_FILE_FLAGS 0x0L)
else()
    set(TTM_VERSION "${PROJECT_VERSION}-dev.3")
    set(TTM_VERSION_REVISION 3)
    set(TTM_VERSION_FILE_FLAGS 0x2L)
endif()
set(TTM_WEBVIEW2_SDK_VERSION "1.0.3650.58")
set(WEBVIEW2_SDK "$ENV{USERPROFILE}/.nuget/packages/microsoft.web.webview2/${TTM_WEBVIEW2_SDK_VERSION}"
    CACHE PATH "Path to the extracted Microsoft.Web.WebView2 NuGet package")
if(NOT EXISTS "${WEBVIEW2_SDK}/build/native/include/WebView2.h")
    message(FATAL_ERROR "Microsoft.Web.WebView2 ${TTM_WEBVIEW2_SDK_VERSION} is required. Set WEBVIEW2_SDK to its extracted NuGet directory.")
endif()
if(NOT CMAKE_VS_PLATFORM_NAME STREQUAL "x64")
    message(FATAL_ERROR "Configure with the Visual Studio generator and -A x64.")
endif()

include(FetchContent)
FetchContent_Declare(nlohmann_json
    URL https://codeload.github.com/nlohmann/json/zip/refs/tags/v3.12.0
    URL_HASH SHA256=34660b5e9a407195d55e8da705ed26cc6d175ce5a6b1fb957e701fb4d5b04022
    DOWNLOAD_EXTRACT_TIMESTAMP FALSE
)
FetchContent_MakeAvailable(nlohmann_json)
configure_file("${nlohmann_json_SOURCE_DIR}/LICENSE.MIT" generated/nlohmann-JSON-LICENSE.txt COPYONLY)
configure_file(native/version.hpp.in generated/version.hpp @ONLY)

function(ttm_compile target)
    target_compile_features(${target} PRIVATE cxx_std_20)
    target_compile_definitions(${target} PRIVATE UNICODE _UNICODE NOMINMAX WIN32_LEAN_AND_MEAN)
    target_compile_options(${target} PRIVATE "$<$<COMPILE_LANGUAGE:CXX>:/utf-8;/W4;/permissive->")
    set_property(TARGET ${target} PROPERTY MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
endfunction()

add_library(ttm_backend STATIC native/api.cpp native/db.cpp native/links.cpp native/profile.cpp native/storage.cpp native/tasks.cpp)
ttm_compile(ttm_backend)
target_link_libraries(ttm_backend PUBLIC nlohmann_json::nlohmann_json
    PRIVATE winsqlite3 ole32 oleaut32 advapi32 urlmon shell32 uuid)

add_executable(ToDoTaskManager WIN32 native/main.cpp native/api_worker.cpp native/quick_add.cpp native/app.rc)
ttm_compile(ToDoTaskManager)
target_include_directories(ToDoTaskManager PRIVATE
    "${CMAKE_CURRENT_BINARY_DIR}/generated" "${WEBVIEW2_SDK}/build/native/include")
target_link_libraries(ToDoTaskManager PRIVATE ttm_backend shell32 shlwapi version dwmapi advapi32
    "${WEBVIEW2_SDK}/build/native/x64/WebView2LoaderStatic.lib")
target_link_options(ToDoTaskManager PRIVATE "/MANIFESTINPUT:${CMAKE_CURRENT_SOURCE_DIR}/native/app.manifest")
set_property(TARGET ToDoTaskManager APPEND PROPERTY LINK_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/native/app.manifest")

add_custom_target(ttm_web_assets ALL
    COMMAND ${CMAKE_COMMAND} -E copy_directory "${CMAKE_CURRENT_SOURCE_DIR}/web" "$<TARGET_FILE_DIR:ToDoTaskManager>/web"
)
add_dependencies(ttm_web_assets ToDoTaskManager)

add_executable(ttm-api-check EXCLUDE_FROM_ALL native/api_check.cpp)
ttm_compile(ttm-api-check)
target_link_libraries(ttm-api-check PRIVATE ttm_backend)
