#include "store.hpp"

#include <windows.h>
#include <shlobj.h>
#include <knownfolders.h>

#include <fstream>
#include <memory>

namespace ttm {
ProfileLock::ProfileLock(const fs::path& directory) {
    fs::create_directories(directory);
    const auto lockPath = directory / L".profile.lock";
    for (int attempt = 0; attempt < 200; ++attempt) {
        HANDLE handle = CreateFileW(lockPath.c_str(), GENERIC_READ | GENERIC_WRITE, 0,
                                    nullptr, OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, nullptr);
        if (handle != INVALID_HANDLE_VALUE) {
            handle_ = handle;
            return;
        }
        if (GetLastError() != ERROR_SHARING_VIOLATION) break;
        Sleep(50);
    }
    throw std::runtime_error("profile lock");
}

ProfileLock::~ProfileLock() {
    if (handle_) CloseHandle(static_cast<HANDLE>(handle_));
}

fs::path profileDirectory(std::optional<fs::path> legacyDirectory) {
    PWSTR raw = nullptr;
    const HRESULT result = SHGetKnownFolderPath(FOLDERID_LocalAppData, KF_FLAG_CREATE, nullptr, &raw);
    const std::unique_ptr<wchar_t, decltype(&CoTaskMemFree)> location(raw, &CoTaskMemFree);
    if (FAILED(result) || !location) throw std::runtime_error("LocalAppData");
    const auto directory = fs::path(location.get()) / L"ToDoTaskManager";
    if (legacyDirectory) {
        ProfileLock lock(directory);
        const auto oldWindow = *legacyDirectory / L"window-settings.json";
        const auto window = directory / L"window-settings.json";
        if (!fs::exists(directory / L"settings.json") && !fs::exists(directory / L"data" / L"tasks.sqlite3")
            && !fs::exists(window) && fs::is_regular_file(oldWindow)) {
            Json settings;
            try {
                std::ifstream input(oldWindow, std::ios::binary);
                settings = Json::parse(input);
            } catch (const Json::exception&) {
                return directory;
            }
            if (settings.is_object() && settings.contains("always_on_top") && settings["always_on_top"].is_boolean())
                writeJsonAtomically(window, settings);
        }
    }
    return directory;
}
} // namespace ttm
