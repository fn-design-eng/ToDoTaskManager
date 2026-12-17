cmake_minimum_required(VERSION 3.24)
project(ToDoTaskManager VERSION 1.0.0 LANGUAGES CXX RC)

set(TTM_DEV_NUMBER 1)
set(TTM_VERSION "${PROJECT_VERSION}-dev.${TTM_DEV_NUMBER}")
set(TTM_WEBVIEW2_SDK_VERSION "1.0.3650.58")
set(WEBVIEW2_SDK "$ENV{USERPROFILE}/.nuget/packages/microsoft.web.webview2/${TTM_WEBVIEW2_SDK_VERSION}"
    CACHE PATH "Path to the extracted Microsoft.Web.WebView2 NuGet package")
if(NOT EXISTS "${WEBVIEW2_SDK}/build/native/include/WebView2.h")
    message(FATAL_ERROR "Microsoft.Web.WebView2 ${TTM_WEBVIEW2_SDK_VERSION} is required. Set WEBVIEW2_SDK to its extracted NuGet directory.")
endif()
if(NOT CMAKE_VS_PLATFORM_NAME STREQUAL "x64")
    message(FATAL_ERROR "Configure with the Visual Studio generator and -A x64.")
endif()
configure_file(native/version.hpp.in generated/version.hpp @ONLY)

add_executable(ToDoTaskManager WIN32 native/main.cpp native/app.rc)
target_compile_features(ToDoTaskManager PRIVATE cxx_std_20)
target_compile_definitions(ToDoTaskManager PRIVATE UNICODE _UNICODE NOMINMAX WIN32_LEAN_AND_MEAN)
target_include_directories(ToDoTaskManager PRIVATE
    "${CMAKE_CURRENT_BINARY_DIR}/generated" "${WEBVIEW2_SDK}/build/native/include")
target_compile_options(ToDoTaskManager PRIVATE "$<$<COMPILE_LANGUAGE:CXX>:/utf-8;/W4;/permissive->")
set_property(TARGET ToDoTaskManager PROPERTY MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
target_link_libraries(ToDoTaskManager PRIVATE ole32 oleaut32 shell32 shlwapi advapi32 version
    "${WEBVIEW2_SDK}/build/native/x64/WebView2LoaderStatic.lib")
target_link_options(ToDoTaskManager PRIVATE "/MANIFESTINPUT:${CMAKE_CURRENT_SOURCE_DIR}/native/app.manifest")
set_property(TARGET ToDoTaskManager APPEND PROPERTY LINK_DEPENDS "${CMAKE_CURRENT_SOURCE_DIR}/native/app.manifest")