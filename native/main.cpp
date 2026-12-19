#include <windows.h>
#include <dwmapi.h>
#include <ole2.h>
#include <shellapi.h>
#include <shobjidl.h>
#include <shlwapi.h>
#include <wrl.h>
#include <WebView2.h>

#include <algorithm>
#include <array>
#include <filesystem>
#include <functional>
#include <fstream>
#include <list>
#include <memory>
#include <string>
#include <string_view>
#include <unordered_map>
#include <utility>

#include "api_worker.hpp"
#include "quick_add.hpp"
#include "resource.h"
#include "version.hpp"

using Microsoft::WRL::Callback;
using Microsoft::WRL::ComPtr;
namespace fs = std::filesystem;

namespace {
constexpr wchar_t windowClass[] = L"ToDoTaskManagerDesktop";
constexpr UINT runDeferred = WM_APP + 1;
constexpr UINT_PTR startupTimer = 1;

constexpr UINT_PTR requestTimer = 2;
constexpr UINT alwaysOnTopCommand = 0x1F00;
constexpr UINT residentCommand = 0x1F10;
constexpr UINT startupCommand = 0x1F20;
constexpr UINT quickAddCommand = 0x1F30;
constexpr UINT hotkeyCommand = 0x1F40;
constexpr UINT trayMessage = WM_APP + 2;
constexpr UINT activateMessage = WM_APP + 3;
constexpr int quickHotkey = 1;
constexpr UINT trayQuick = 101, trayShow = 102, trayQuit = 103;
constexpr wchar_t runKey[] = L"Software\\Microsoft\\Windows\\CurrentVersion\\Run";
constexpr wchar_t runValue[] = L"ToDoTaskManager";
constexpr wchar_t instanceProperty[] = L"ToDoTaskManagerNormalInstance";
constexpr std::wstring_view localOrigin = L"https://app.todo-task-manager.invalid";
constexpr std::wstring_view localRoot = L"https://app.todo-task-manager.invalid/";

struct FreeComString {
    void operator()(wchar_t* value) const { CoTaskMemFree(value); }
};

std::wstring takeString(wchar_t* value) {
    const std::unique_ptr<wchar_t, FreeComString> owned(value);
    return value ? value : L"";
}

std::pair<std::wstring_view, std::wstring_view> splitLine(std::wstring_view value) {
    const auto position = value.find(L'\n');
    if (position == value.npos) return {value, {}};
    return {value.substr(0, position), value.substr(position + 1)};
}

int dimension(std::wstring_view value) {
    if (value.empty() || value.size() > 5) return 0;
    int number = 0;
    for (const auto digit : value) {
        if (digit < L'0' || digit > L'9') return 0;
        number = number * 10 + digit - L'0';
    }
    return number;
}

RECT workArea(HWND window) {
    MONITORINFO monitor{sizeof(monitor)};
    GetMonitorInfoW(MonitorFromWindow(window, MONITOR_DEFAULTTONEAREST), &monitor);
    return monitor.rcWork;
}

std::wstring choosePath(HWND owner, bool save, bool folder, bool database,
                        std::wstring_view filename = {}, const fs::path& directory = {}) {
    ComPtr<IFileDialog> dialog;
    const auto& type = save ? CLSID_FileSaveDialog : CLSID_FileOpenDialog;
    if (FAILED(CoCreateInstance(type, nullptr, CLSCTX_INPROC_SERVER, IID_PPV_ARGS(&dialog)))) return {};
    FILEOPENDIALOGOPTIONS options{};
    dialog->GetOptions(&options);
    dialog->SetOptions(options | FOS_FORCEFILESYSTEM | FOS_NOCHANGEDIR
        | (folder ? FOS_PICKFOLDERS : 0));
    dialog->SetTitle(folder ? L"フォルダーを選択" : database
        ? (save ? L"新しいデータベースを作成" : L"データベースを開く")
        : (save ? L"ファイルを保存" : L"ファイルを選択"));
    if (database) {
        const COMDLG_FILTERSPEC filters[]{{L"データベース", L"*.sqlite3;*.db"}, {L"すべてのファイル", L"*.*"}};
        dialog->SetFileTypes(save ? 1 : 2, filters);
        if (save) {
            dialog->SetDefaultExtension(L"sqlite3");
            dialog->SetFileName(L"tasks.sqlite3");
        }
    }
    if (!directory.empty()) {
        ComPtr<IShellItem> location;
        if (SUCCEEDED(SHCreateItemFromParsingName(directory.c_str(), nullptr, IID_PPV_ARGS(&location))))
            dialog->SetFolder(location.Get());
    }
    if (!filename.empty()) dialog->SetFileName(std::wstring(filename).c_str());
    if (FAILED(dialog->Show(owner))) return {};
    ComPtr<IShellItem> item;
    if (FAILED(dialog->GetResult(&item))) return {};
    wchar_t* name = nullptr;
    item->GetDisplayName(SIGDN_FILESYSPATH, &name);
    return takeString(name);
}

struct PendingRequest {
    ComPtr<ICoreWebView2WebResourceRequestedEventArgs> args;
    ComPtr<ICoreWebView2Deferral> deferral;
    std::future<ttm::ApiReply> result;
};

struct App;
struct Window : std::enable_shared_from_this<Window> {
    App& app;
    const std::wstring task;
    const std::wstring dataScope;
    HWND hwnd = nullptr;
    ComPtr<ICoreWebView2Controller> controller;
    ComPtr<ICoreWebView2> view;
    std::unordered_map<UINT_PTR, std::function<void()>> deferred;
    UINT_PTR nextAction = 0;
    std::list<PendingRequest> requests;
    bool navigated = false;
    bool ready = false;
    bool fitted = false;
    bool closing = false;
    bool loadFailed = false;
    bool applyingTitleTheme = false;

    Window(App& owner, std::wstring id = {}, std::wstring scope = {})
        : app(owner), task(std::move(id)), dataScope(std::move(scope)) {}
    ~Window() {
        if (controller) controller->Close();
    }
    bool detail() const { return !task.empty(); }
    bool create(HWND parent);
    void updateTitleTheme(HWND target);
    void addAlwaysOnTopMenu();
    void updateAlwaysOnTopMenu();
    void toggleAlwaysOnTop();
    void createBrowser();
    void setupBrowser(ICoreWebView2Controller* instance);
    void navigate();
    void resizeBrowser();
    void showBrowser();
    void fit(int width, int height);
    void message(ICoreWebView2WebMessageReceivedEventArgs* args);
    void resource(ICoreWebView2WebResourceRequestedEventArgs* args);
    void sendResponse(ICoreWebView2WebResourceRequestedEventArgs* args, int status,
                      const std::string& bytes, std::wstring_view type);
    void sendJson(ICoreWebView2WebResourceRequestedEventArgs* args, const ttm::ApiReply& reply);
    void pollRequests();
    void receiveFiles(ICoreWebView2WebMessageReceivedEventArgs* args);
    void post(std::wstring_view key, std::wstring_view value = {}) const;
    void defer(std::function<void()> action);
    void closeDetail(std::wstring_view comment, std::wstring_view deleted = {});
    static LRESULT CALLBACK proc(HWND hwnd, UINT message, WPARAM wparam, LPARAM lparam);
};

struct App {
    HINSTANCE instance;
    const fs::path directory;
    const fs::path profile;
    const bool demo;
    const bool normal;
    const bool startupLaunch;
    ttm::ApiWorker api;
    std::unique_ptr<ttm::QuickAdd> quick;
    ttm::Json preferences = ttm::Json::object();
    bool resident = false;
    bool trayAdded = false;
    bool hotkeyAdded = false;
    bool quitting = false;
    bool startupEnabled = false;
    bool shiftedHotkey = false;
    bool showOnReady = true;
    UINT taskbarCreated = RegisterWindowMessageW(L"TaskbarCreated");
    ComPtr<ICoreWebView2Environment> environment;
    std::shared_ptr<Window> main, detail;
    std::unordered_map<std::wstring, std::wstring> drafts;
    ULONGLONG deadline = 0;

    App(HINSTANCE instance, fs::path directory, fs::path profile, std::optional<fs::path> explicitPath,
        bool demo, bool normal, bool startupLaunch)
        : instance(instance), directory(std::move(directory)), profile(std::move(profile)), demo(demo),
          normal(normal), startupLaunch(startupLaunch),
          api(this->profile, std::move(explicitPath), demo, normal ? std::optional<fs::path>(this->directory) : std::nullopt) {
        if (!normal) return;
        try {
            std::ifstream input(this->profile / L"window-settings.json", std::ios::binary);
            if (input) {
                auto value = ttm::Json::parse(input);
                if (value.is_object()) preferences = std::move(value);
            }
        } catch (...) {}
        resident = preferences.contains("resident") && preferences["resident"] == true;
        shiftedHotkey = preferences.contains("shifted_hotkey") && preferences["shifted_hotkey"] == true;
        showOnReady = !startupLaunch;
    }

    bool readAlwaysOnTop() const {
        return normal && preferences.contains("always_on_top") &&
            preferences["always_on_top"].is_boolean() && preferences["always_on_top"].get<bool>();
    }

    void savePreference(const char* key, bool enabled) {
        if (!normal) return;
        auto updated = preferences;
        updated[key] = enabled;
        ttm::writeJsonAtomically(profile / L"window-settings.json", updated);
        preferences = std::move(updated);
    }

    void saveAlwaysOnTop(bool enabled) {
        savePreference("always_on_top", enabled);
    }

    void initializeResident();
    void setResident(bool enabled);
    void toggleStartup();
    void refreshMenu();
    void showMain();
    void showTrayMenu();
    void requestQuit();
    void removeResident();
    bool addTray();
    void registerHotkey();
    void toggleHotkey();
    void initializeQuick();
    std::wstring startupLaunchCommand() const;
    bool readStartup(std::wstring* command = nullptr) const;
    bool writeStartup(bool enabled);
    void error(const wchar_t* message) const;
    void pollStartup();
    void openDetail(std::wstring id, std::wstring scope);
    void fail(const wchar_t* error) const {
        MessageBoxW(main ? main->hwnd : nullptr, error, L"ToDoTaskManager", MB_OK | MB_ICONERROR);
        if (main && main->hwnd) DestroyWindow(main->hwnd);
    }
};

void App::pollStartup() {
    if (main->ready || GetTickCount64() >= deadline) {
        KillTimer(main->hwnd, startupTimer);
        if (!main->ready) fail(L"画面の読み込みがタイムアウトしました。");
    }
}

void App::openDetail(std::wstring id, std::wstring scope) {
    if (detail) {
        SetForegroundWindow(detail->hwnd);
        return;
    }
    detail = std::make_shared<Window>(*this, std::move(id), std::move(scope));
    if (!detail->create(main->hwnd)) {
        detail.reset();
        return;
    }
    EnableWindow(main->hwnd, FALSE);
    detail->createBrowser();
}

bool Window::create(HWND parent) {
    const auto title = detail() ? L"タスクの詳細" : L"ToDoTaskManager";
    DWORD extendedStyle = detail() ? WS_EX_DLGMODALFRAME : 0;
    if (!detail() && app.readAlwaysOnTop()) extendedStyle |= WS_EX_TOPMOST;
    hwnd = CreateWindowExW(extendedStyle, windowClass, title, WS_OVERLAPPEDWINDOW,
        CW_USEDEFAULT, CW_USEDEFAULT, 520, 360, parent, nullptr, app.instance, this);
    if (!hwnd) return false;

    updateTitleTheme(hwnd);
    if (!detail()) {
        addAlwaysOnTopMenu();
        updateAlwaysOnTopMenu();
    }

    const auto area = workArea(parent ? parent : hwnd);
    const auto dpi = int(GetDpiForWindow(hwnd));
    RECT size{0, 0, MulDiv(detail() ? 540 : 360, dpi, 96), MulDiv(detail() ? 530 : 320, dpi, 96)};
    AdjustWindowRectExForDpi(&size, WS_OVERLAPPEDWINDOW, FALSE,
        detail() ? WS_EX_DLGMODALFRAME : 0, dpi);
    const auto width = std::min(size.right - size.left, area.right - area.left);
    const auto height = std::min(size.bottom - size.top, area.bottom - area.top);
    RECT owner{};
    if (parent) GetWindowRect(parent, &owner);
    const auto x = parent ? std::clamp(owner.left, area.left, area.right - width)
                          : area.left + (area.right - area.left - width) / 2;
    const auto y = parent ? std::clamp(owner.top, area.top, area.bottom - height)
                          : area.top + (area.bottom - area.top - height) / 2;
    SetWindowPos(hwnd, nullptr, x, y, width, height, SWP_NOZORDER | SWP_NOACTIVATE);
    return true;
}

void Window::updateTitleTheme(HWND target) {
    if (!target || applyingTitleTheme) return;
    applyingTitleTheme = true;
    HIGHCONTRASTW contrast{sizeof(contrast)};
    const bool highContrast = SystemParametersInfoW(SPI_GETHIGHCONTRAST, sizeof(contrast), &contrast, 0)
        && (contrast.dwFlags & HCF_HIGHCONTRASTON);
    const BOOL dark = !highContrast && ttm::systemTheme() == "dark";
    // Attribute 20 is supported on current Windows versions. Older builds used 19.
    constexpr auto immersiveDarkMode = static_cast<DWMWINDOWATTRIBUTE>(20);
    constexpr auto legacyImmersiveDarkMode = static_cast<DWMWINDOWATTRIBUTE>(19);
    if (FAILED(DwmSetWindowAttribute(target, immersiveDarkMode, &dark, sizeof(dark))))
        DwmSetWindowAttribute(target, legacyImmersiveDarkMode, &dark, sizeof(dark));
    applyingTitleTheme = false;
}

void Window::addAlwaysOnTopMenu() {
    const auto menu = GetSystemMenu(hwnd, FALSE);
    if (!menu) return;
    if (AppendMenuW(menu, MF_SEPARATOR, 0, nullptr)) {
        AppendMenuW(menu, MF_STRING | MF_UNCHECKED, alwaysOnTopCommand, L"常に前面に表示");
        if (app.normal) {
            AppendMenuW(menu, MF_STRING, quickAddCommand, L"クイック追加");
            AppendMenuW(menu, MF_STRING, residentCommand, L"通知領域に常駐");
            AppendMenuW(menu, MF_STRING, startupCommand, L"Windows ログオン時に起動");
            AppendMenuW(menu, MF_STRING, hotkeyCommand, L"追加キーを Ctrl+Alt+N / Ctrl+Alt+Shift+N に切り替え");
            app.refreshMenu();
        }
    }
}

void Window::updateAlwaysOnTopMenu() {
    if (detail()) return;
    if (const auto menu = GetSystemMenu(hwnd, FALSE)) {
        const bool topmost = (GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST) != 0;
        CheckMenuItem(menu, alwaysOnTopCommand, MF_BYCOMMAND | (topmost ? MF_CHECKED : MF_UNCHECKED));
    }
}

void Window::toggleAlwaysOnTop() {
    const bool topmost = (GetWindowLongPtrW(hwnd, GWL_EXSTYLE) & WS_EX_TOPMOST) != 0;
    constexpr UINT flags = SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE;
    if (!SetWindowPos(hwnd, topmost ? HWND_NOTOPMOST : HWND_TOPMOST, 0, 0, 0, 0, flags)) {
        MessageBoxW(hwnd, L"最前面表示を切り替えられませんでした。", L"ToDoTaskManager", MB_OK | MB_ICONERROR);
        return;
    }
    try {
        app.saveAlwaysOnTop(!topmost);
    } catch (...) {
        SetWindowPos(hwnd, topmost ? HWND_TOPMOST : HWND_NOTOPMOST, 0, 0, 0, 0, flags);
        MessageBoxW(hwnd, L"最前面表示の設定を保存できません。アプリのフォルダーへのアクセス権を確認してください。",
                    L"ToDoTaskManager", MB_OK | MB_ICONERROR);
    }
    updateAlwaysOnTopMenu();
}

void App::error(const wchar_t* message) const {
    MessageBoxW(main ? main->hwnd : nullptr, message, L"ToDoTaskManager", MB_OK | MB_ICONWARNING);
}

std::wstring App::startupLaunchCommand() const {
    std::wstring executable(32768, L'\0');
    const auto length = GetModuleFileNameW(nullptr, executable.data(), DWORD(executable.size()));
    if (!length || length == executable.size()) return {};
    executable.resize(length);
    return L"\"" + executable + L"\" --startup";
}

bool App::readStartup(std::wstring* command) const {
    wchar_t value[32768]{};
    DWORD bytes = sizeof(value);
    if (RegGetValueW(HKEY_CURRENT_USER, runKey, runValue, RRF_RT_REG_SZ, nullptr, value, &bytes) != ERROR_SUCCESS)
        return false;
    if (command) *command = value;
    return value[0] != L'\0';
}

bool App::writeStartup(bool enabled) {
    if (!normal) return false;
    HKEY key = nullptr;
    if (RegCreateKeyExW(HKEY_CURRENT_USER, runKey, 0, nullptr, 0, KEY_SET_VALUE, nullptr, &key, nullptr) != ERROR_SUCCESS) {
        error(L"Windows ログオン時の起動設定を変更できませんでした。");
        return false;
    }
    LONG result;
    if (enabled) {
        const auto command = startupLaunchCommand();
        if (command.empty() || command.size() > 260) {
            RegCloseKey(key);
            error(L"実行ファイルのパスが長いため、Windows ログオン時の起動を登録できません。");
            return false;
        }
        result = RegSetValueExW(key, runValue, 0, REG_SZ, reinterpret_cast<const BYTE*>(command.c_str()),
                                DWORD((command.size() + 1) * sizeof(wchar_t)));
    } else {
        result = RegDeleteValueW(key, runValue);
        if (result == ERROR_FILE_NOT_FOUND) result = ERROR_SUCCESS;
    }
    RegCloseKey(key);
    if (result != ERROR_SUCCESS) {
        error(L"Windows ログオン時の起動設定を変更できませんでした。");
        return false;
    }
    startupEnabled = enabled;
    return true;
}

void App::refreshMenu() {
    if (!main || !main->hwnd) return;
    const auto menu = GetSystemMenu(main->hwnd, FALSE);
    if (!menu) return;
    CheckMenuItem(menu, residentCommand, MF_BYCOMMAND | (resident ? MF_CHECKED : MF_UNCHECKED));
    CheckMenuItem(menu, startupCommand, MF_BYCOMMAND | (startupEnabled ? MF_CHECKED : MF_UNCHECKED));
    ModifyMenuW(menu, hotkeyCommand, MF_BYCOMMAND | MF_STRING, hotkeyCommand,
        shiftedHotkey ? L"追加キーを Ctrl+Alt+N に変更" : L"追加キーを Ctrl+Alt+Shift+N に変更");
    if (!resident) EnableMenuItem(menu, hotkeyCommand, MF_BYCOMMAND | MF_GRAYED);
    else EnableMenuItem(menu, hotkeyCommand, MF_BYCOMMAND | MF_ENABLED);
}

bool App::addTray() {
    NOTIFYICONDATAW icon{sizeof(icon)};
    icon.hWnd = main->hwnd;
    icon.uID = 1;
    icon.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP;
    icon.uCallbackMessage = trayMessage;
    icon.hIcon = LoadIconW(instance, MAKEINTRESOURCEW(IDI_APP));
    wcscpy_s(icon.szTip, L"ToDoTaskManager");
    trayAdded = Shell_NotifyIconW(NIM_ADD, &icon) != FALSE;
    return trayAdded;
}

void App::registerHotkey() {
    if (hotkeyAdded) UnregisterHotKey(main->hwnd, quickHotkey);
    hotkeyAdded = false;
    if (!resident) return;
    hotkeyAdded = RegisterHotKey(main->hwnd, quickHotkey, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT |
                                (shiftedHotkey ? MOD_SHIFT : 0), 'N') != FALSE;
    if (!hotkeyAdded)
        error(L"クイック追加キーを登録できませんでした。通知領域のメニューから追加できます。");
}

void App::removeResident() {
    if (hotkeyAdded && main && main->hwnd) UnregisterHotKey(main->hwnd, quickHotkey);
    hotkeyAdded = false;
    if (trayAdded && main && main->hwnd) {
        NOTIFYICONDATAW icon{sizeof(icon)};
        icon.hWnd = main->hwnd;
        icon.uID = 1;
        Shell_NotifyIconW(NIM_DELETE, &icon);
    }
    trayAdded = false;
}

void App::initializeResident() {
    if (!normal) return;
    startupEnabled = readStartup();
    // Refresh only this application's previously registered command after moving the EXE.
    if (startupEnabled && !startupLaunch) {
        std::wstring oldCommand;
        readStartup(&oldCommand);
        const auto current = startupLaunchCommand();
        constexpr std::wstring_view suffix = L"\" --startup";
        if (oldCommand != current && oldCommand.starts_with(L"\"") && oldCommand.ends_with(suffix)) {
            const auto oldPath = oldCommand.substr(1, oldCommand.size() - suffix.size() - 1);
            if (fs::path(oldPath).filename() == L"ToDoTaskManager.exe") writeStartup(true);
        }
    }
    if (resident) {
        if (addTray()) registerHotkey();
        else {
            resident = false;
            showOnReady = true;
            error(L"通知領域にアイコンを追加できませんでした。");
        }
    }
    refreshMenu();
}

void App::setResident(bool enabled) {
    if (!normal || enabled == resident) return;
    if (enabled && !addTray()) {
        error(L"通知領域にアイコンを追加できませんでした。");
        return;
    }
    if (!enabled && startupEnabled && !writeStartup(false)) return;
    try {
        savePreference("resident", enabled);
    } catch (...) {
        if (enabled) removeResident();
        error(L"常駐設定を保存できませんでした。");
        return;
    }
    resident = enabled;
    if (enabled) registerHotkey();
    else {
        removeResident();
        showMain();
    }
    refreshMenu();
}

void App::toggleStartup() {
    if (!normal) return;
    const bool wasResident = resident;
    if (!startupEnabled && !resident) setResident(true);
    if (!startupEnabled && !resident) return;
    if (!writeStartup(!startupEnabled) && !wasResident) setResident(false);
    refreshMenu();
}

void App::toggleHotkey() {
    if (!resident) return;
    try {
        savePreference("shifted_hotkey", !shiftedHotkey);
        shiftedHotkey = !shiftedHotkey;
        registerHotkey();
        refreshMenu();
    } catch (...) {
        error(L"追加キーの設定を保存できませんでした。");
    }
}

void App::showMain() {
    quitting = false;
    showOnReady = true;
    if (!main || !main->hwnd) return;
    if (IsIconic(main->hwnd)) ShowWindow(main->hwnd, SW_RESTORE);
    else ShowWindow(main->hwnd, SW_SHOW);
    SetForegroundWindow(detail && detail->hwnd ? detail->hwnd : main->hwnd);
}

void App::showTrayMenu() {
    if (!main || !main->hwnd) return;
    POINT point{};
    GetCursorPos(&point);
    const auto menu = CreatePopupMenu();
    if (!menu) return;
    AppendMenuW(menu, MF_STRING, trayQuick, L"クイック追加");
    AppendMenuW(menu, MF_STRING, trayShow, L"本体を表示");
    AppendMenuW(menu, MF_SEPARATOR, 0, nullptr);
    AppendMenuW(menu, MF_STRING, trayQuit, L"終了");
    SetForegroundWindow(main->hwnd);
    const auto command = TrackPopupMenu(menu, TPM_RETURNCMD | TPM_NONOTIFY | TPM_RIGHTBUTTON,
                                         point.x, point.y, 0, main->hwnd, nullptr);
    DestroyMenu(menu);
    PostMessageW(main->hwnd, WM_NULL, 0, 0);
    if (command == trayQuick && quick) quick->show();
    if (command == trayShow) showMain();
    if (command == trayQuit) requestQuit();
}

void App::requestQuit() {
    if (!main || !main->hwnd) return;
    quitting = true;
    if (detail && detail->hwnd) {
        SendMessageW(detail->hwnd, WM_CLOSE, 0, 0);
        return;
    }
    if (quick) quick->close();
    DestroyWindow(main->hwnd);
}

void App::initializeQuick() {
    if (!normal) return;
    quick = std::make_unique<ttm::QuickAdd>(instance,
        [this] { return api.submit("GET", "/api/quick-tasks", ""); },
        [this](std::wstring title, std::string project, std::string path) {
            const ttm::Json body = {{"title", ttm::utf8(title)}, {"project_id", project},
                                    {"expected_storage_path", path}};
            return api.submit("POST", "/api/quick-tasks", body.dump());
        },
        [this] {
            if (main && main->hwnd) main->post(L"quickTaskAdded");
        },
        [this] { showMain(); });
}

void Window::createBrowser() {
    const auto result = app.environment->CreateCoreWebView2Controller(hwnd,
        Callback<ICoreWebView2CreateCoreWebView2ControllerCompletedHandler>(
            [weak = weak_from_this()](HRESULT error, ICoreWebView2Controller* instance) -> HRESULT {
                const auto window = weak.lock();
                if (!window || !window->hwnd) return S_OK;
                if (SUCCEEDED(error) && instance) {
                    window->setupBrowser(instance);
                } else if (window->detail()) {
                    MessageBoxW(window->app.main->hwnd, L"詳細ウィンドウを開けませんでした。", L"ToDoTaskManager", MB_OK | MB_ICONERROR);
                    window->closeDetail({});
                } else {
                    window->app.fail(L"WebView2 の画面を作成できませんでした。");
                }
                return S_OK;
            }).Get());
    if (FAILED(result)) {
        if (detail()) closeDetail({});
        else app.fail(L"WebView2 の画面を作成できませんでした。");
    }
}

void Window::setupBrowser(ICoreWebView2Controller* instance) {
    controller = instance;
    if (FAILED(controller->get_CoreWebView2(&view)) || !view) {
        if (detail()) closeDetail({});
        else app.fail(L"WebView2 の画面を取得できませんでした。");
        return;
    }
    ComPtr<ICoreWebView2Settings> settings;
    view->get_Settings(&settings);
    if (settings) {
        settings->put_AreHostObjectsAllowed(FALSE);
        settings->put_AreDefaultContextMenusEnabled(FALSE);
        settings->put_AreDevToolsEnabled(FALSE);
        settings->put_IsStatusBarEnabled(FALSE);
    }
    EventRegistrationToken token{};
    const auto weak = weak_from_this();
    view->add_NavigationStarting(Callback<ICoreWebView2NavigationStartingEventHandler>(
        [weak](ICoreWebView2*, ICoreWebView2NavigationStartingEventArgs* args) -> HRESULT {
            wchar_t* raw = nullptr;
            args->get_Uri(&raw);
            const auto url = takeString(raw);
            const auto window = weak.lock();
            if (!window || (!url.starts_with(localRoot)
                && !url.starts_with(L"blob:https://app.todo-task-manager.invalid/"))) args->put_Cancel(TRUE);
            return S_OK;
        }).Get(), &token);
    view->add_FrameNavigationStarting(Callback<ICoreWebView2NavigationStartingEventHandler>(
        [](ICoreWebView2*, ICoreWebView2NavigationStartingEventArgs* args) -> HRESULT {
            return args->put_Cancel(TRUE);
        }).Get(), &token);
    view->add_NewWindowRequested(Callback<ICoreWebView2NewWindowRequestedEventHandler>(
        [](ICoreWebView2*, ICoreWebView2NewWindowRequestedEventArgs* args) -> HRESULT {
            return args->put_Handled(TRUE);
        }).Get(), &token);
    view->add_WebMessageReceived(Callback<ICoreWebView2WebMessageReceivedEventHandler>(
        [weak](ICoreWebView2*, ICoreWebView2WebMessageReceivedEventArgs* args) -> HRESULT {
            if (const auto window = weak.lock(); window && window->hwnd) window->message(args);
            return S_OK;
        }).Get(), &token);
    ComPtr<ICoreWebView2_22> sourceFilter;
    const auto filter = SUCCEEDED(view.As(&sourceFilter))
        ? sourceFilter->AddWebResourceRequestedFilterWithRequestSourceKinds(
            L"https://app.todo-task-manager.invalid/*", COREWEBVIEW2_WEB_RESOURCE_CONTEXT_ALL,
            COREWEBVIEW2_WEB_RESOURCE_REQUEST_SOURCE_KINDS_DOCUMENT)
        : view->AddWebResourceRequestedFilter(L"https://app.todo-task-manager.invalid/*",
                                             COREWEBVIEW2_WEB_RESOURCE_CONTEXT_ALL);
    if (FAILED(filter) || FAILED(view->add_WebResourceRequested(Callback<ICoreWebView2WebResourceRequestedEventHandler>(
        [weak](ICoreWebView2*, ICoreWebView2WebResourceRequestedEventArgs* args) -> HRESULT {
            if (const auto window = weak.lock(); window && window->hwnd) window->resource(args);
            return S_OK;
        }).Get(), &token))) {
        if (detail()) closeDetail({});
        else app.fail(L"アプリ内の画面を準備できませんでした。");
        return;
    }
    ComPtr<ICoreWebView2_4> downloads;
    if (SUCCEEDED(view.As(&downloads))) {
        downloads->add_DownloadStarting(Callback<ICoreWebView2DownloadStartingEventHandler>(
            [weak](ICoreWebView2*, ICoreWebView2DownloadStartingEventArgs* args) -> HRESULT {
                const auto window = weak.lock();
                if (!window || !window->hwnd) return args->put_Cancel(TRUE);
                ComPtr<ICoreWebView2Deferral> deferral;
                if (FAILED(args->GetDeferral(&deferral))) return args->put_Cancel(TRUE);
                args->put_Handled(TRUE);
                args->put_Cancel(TRUE);
                const ComPtr<ICoreWebView2DownloadStartingEventArgs> download(args);
                window->defer([weak, download, deferral] {
                    if (const auto target = weak.lock(); target && target->hwnd) {
                        wchar_t* raw = nullptr;
                        download->get_ResultFilePath(&raw);
                        const auto name = fs::path(takeString(raw)).filename().wstring();
                        const auto path = choosePath(target->hwnd, true, false, false, name);
                        if (!path.empty() && SUCCEEDED(download->put_ResultFilePath(path.c_str())))
                            download->put_Cancel(FALSE);
                    }
                    deferral->Complete();
                });
                return S_OK;
            }).Get(), &token);
    }
    resizeBrowser();
    navigate();
}

void Window::navigate() {
    if (navigated || !view) return;
    navigated = true;
    const auto url = std::wstring(localRoot) + (detail() ? L"#detail=" + task : L"");
    view->Navigate(url.c_str());
}

void Window::sendResponse(ICoreWebView2WebResourceRequestedEventArgs* args, int status,
                          const std::string& bytes, std::wstring_view type) {
    ComPtr<IStream> stream;
    stream.Attach(SHCreateMemStream(reinterpret_cast<const BYTE*>(bytes.data()), static_cast<UINT>(bytes.size())));
    if (!stream) return;

    const wchar_t* phrase = status == 200 ? L"OK" : status == 201 ? L"Created" : status == 404 ? L"Not Found"
        : status == 403 ? L"Forbidden" : status == 409 ? L"Conflict" : status == 413 ? L"Content Too Large"
        : status == 415 ? L"Unsupported Media Type" : status >= 500 ? L"Internal Server Error" : L"Bad Request";
    const auto headers = L"Content-Type: " + std::wstring(type)
        + L"\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\n"
          L"Referrer-Policy: no-referrer\r\n"
          L"Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
          L"img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'\r\n";
    ComPtr<ICoreWebView2WebResourceResponse> response;
    if (SUCCEEDED(app.environment->CreateWebResourceResponse(stream.Get(), status, phrase, headers.c_str(), &response)))
        args->put_Response(response.Get());
}

void Window::sendJson(ICoreWebView2WebResourceRequestedEventArgs* args, const ttm::ApiReply& reply) {
    sendResponse(args, reply.status, reply.body.dump(-1, ' ', false, ttm::Json::error_handler_t::replace),
                 L"application/json; charset=utf-8");
}

void Window::resource(ICoreWebView2WebResourceRequestedEventArgs* args) {
    try {
        ComPtr<ICoreWebView2WebResourceRequest> request;
        if (FAILED(args->get_Request(&request)) || !request) throw ttm::AppError("要求を読み取れません。");
        wchar_t* raw = nullptr;
        request->get_Uri(&raw);
        auto uri = takeString(raw);
        if (!uri.starts_with(localRoot)) throw ttm::AppError("接続先が正しくありません。", 403);
        const auto suffix = std::wstring_view(uri).substr(localOrigin.size());
        const auto path = suffix.substr(0, suffix.find_first_of(L"?#"));
        raw = nullptr;
        request->get_Method(&raw);
        const auto method = takeString(raw);

        if (!path.starts_with(L"/api/")) {
            if (method != L"GET") throw ttm::AppError("ページまたはファイルが見つかりません。", 404);
            constexpr std::wstring_view filenames[] = {
                L"/index.html", L"/app.js", L"/desktop.js", L"/calendar.js", L"/select.js", L"/links.js",
                L"/reorder.js", L"/styles.css", L"/notebook.css",
            };
            const auto asset = path == L"/" ? L"/index.html" : path;
            if (std::find(std::begin(filenames), std::end(filenames), asset) == std::end(filenames))
                throw ttm::AppError("ページまたはファイルが見つかりません。", 404);
            std::ifstream file(app.directory / L"web" / asset.substr(1), std::ios::binary);
            if (!file) throw ttm::AppError("画面ファイルが見つかりません。webフォルダーを確認してください。", 404);
            std::string bytes{std::istreambuf_iterator<char>(file), std::istreambuf_iterator<char>()};
            const auto type = asset.ends_with(L".js") ? L"text/javascript; charset=utf-8"
                : asset.ends_with(L".css") ? L"text/css; charset=utf-8" : L"text/html; charset=utf-8";
            sendResponse(args, 200, bytes, type);
            return;
        }

        raw = nullptr;
        if (!view || FAILED(view->get_Source(&raw)) || !takeString(raw).starts_with(localRoot))
            throw ttm::AppError("接続先が正しくありません。", 403);
        ComPtr<ICoreWebView2HttpRequestHeaders> headers;
        if (FAILED(request->get_Headers(&headers)) || !headers) throw ttm::AppError("要求を読み取れません。");
        const auto header = [&headers](const wchar_t* name) {
            wchar_t* value = nullptr;
            headers->GetHeader(name, &value);
            return takeString(value);
        };
        const auto site = header(L"Sec-Fetch-Site");
        if ((!site.empty() && site != L"same-origin")
            || (method != L"GET" && header(L"Origin") != localOrigin))
            throw ttm::AppError("別のサイトからの更新要求は受け付けません。", 403);
        std::string body;
        if (method != L"GET" && method != L"DELETE") {
            const auto type = header(L"Content-Type");
            if (std::wstring_view(type).substr(0, type.find(L';')) != L"application/json")
                throw ttm::AppError("Content-Typeはapplication/jsonを指定してください。", 415);
            ComPtr<IStream> stream;
            request->get_Content(&stream);
            if (stream) {
                std::array<char, 16384> buffer{};
                ULONG count = 0;
                do {
                    const auto result = stream->Read(buffer.data(), static_cast<ULONG>(buffer.size()), &count);
                    if (FAILED(result)) throw ttm::AppError("JSONを読み取れませんでした。");
                    if (body.size() + count > ttm::maxBodyBytes)
                        throw ttm::AppError("リクエストのサイズが上限を超えています。", 413);
                    body.append(buffer.data(), count);
                } while (count != 0);
            }
        }

        PendingRequest pending;
        pending.args = args;
        const auto narrowMethod = ttm::utf8(method);
        const auto narrowPath = ttm::utf8(path);
        if (!SetTimer(hwnd, requestTimer, 10, nullptr))
            throw ttm::AppError("要求を処理できませんでした。", 500);
        if (FAILED(args->GetDeferral(&pending.deferral)))
            throw ttm::AppError("要求を処理できませんでした。", 500);
        try {
            pending.result = app.api.submit(narrowMethod, narrowPath, std::move(body));
            requests.push_back(std::move(pending));
        } catch (...) {
            if (pending.deferral) pending.deferral->Complete();
            throw;
        }
    } catch (const ttm::AppError& error) {
        sendJson(args, {error.status, {{"error", error.what()}}});
    } catch (const std::exception&) {
        sendJson(args, {500, {{"error", "画面の要求を処理できませんでした。"}}});
    }
}

void Window::pollRequests() {
    for (auto item = requests.begin(); item != requests.end();) {
        if (item->result.wait_for(std::chrono::milliseconds(0)) != std::future_status::ready) {
            ++item;
            continue;
        }
        try {
            sendJson(item->args.Get(), item->result.get());
        } catch (const std::exception&) {
            sendJson(item->args.Get(), {500, {{"error", "画面の要求を処理できませんでした。"}}});
        }
        item->deferral->Complete();
        item = requests.erase(item);
    }
    if (requests.empty()) KillTimer(hwnd, requestTimer);
}

void Window::resizeBrowser() {
    if (!controller) return;
    RECT client{};
    GetClientRect(hwnd, &client);
    controller->put_Bounds(client);
}

void Window::fit(int width, int height) {
    if (IsZoomed(hwnd)) return;
    const auto dpi = int(GetDpiForWindow(hwnd));
    const auto area = workArea(hwnd);
    RECT frame{}, client{};
    GetWindowRect(hwnd, &frame);
    GetClientRect(hwnd, &client);
    if (width > 0) {
        const auto ideal = MulDiv(std::clamp(width, 360, 520), dpi, 96);
        const auto available = std::max(MulDiv(320, dpi, 96), int((area.right - area.left) * .85));
        const auto target = std::min(ideal, available) + frame.right - frame.left - client.right;
        frame.right = frame.left + target;
    }
    if (height > 0) {
        const auto minimum = MulDiv(300, dpi, 96);
        const auto frameHeight = frame.bottom - frame.top - client.bottom;
        const auto available = detail() ? area.bottom - area.top - frameHeight - MulDiv(16, dpi, 96)
                                        : LONG((area.bottom - area.top) * .8);
        frame.bottom = frame.top + std::clamp(LONG(MulDiv(height, dpi, 96)), LONG(minimum),
            std::max(LONG(minimum), available)) + frameHeight;
    }
    const auto w = frame.right - frame.left;
    const auto h = frame.bottom - frame.top;
    const auto left = width > 0 && !fitted ? area.left + (area.right - area.left - w) / 2 : frame.left;
    const auto x = std::clamp(left, area.left, std::max(area.left, area.right - w));
    const auto y = std::clamp(frame.top, area.top, std::max(area.top, area.bottom - h));
    if (width > 0 || height > 0)
        SetWindowPos(hwnd, nullptr, x, y, w, h, SWP_NOACTIVATE | SWP_NOZORDER);
}

void Window::post(std::wstring_view key, std::wstring_view value) const {
    if (view && hwnd) {
        const auto message = std::wstring(key) + L"\n" + std::wstring(value);
        view->PostWebMessageAsString(message.c_str());
    }
}

void Window::defer(std::function<void()> action) {
    const auto id = ++nextAction;
    deferred.emplace(id, std::move(action));
    if (!PostMessageW(hwnd, runDeferred, id, 0)) deferred.erase(id);
}

void Window::receiveFiles(ICoreWebView2WebMessageReceivedEventArgs* args) {
    ComPtr<ICoreWebView2WebMessageReceivedEventArgs2> withObjects;
    if (FAILED(args->QueryInterface(IID_PPV_ARGS(&withObjects)))) return;
    ComPtr<ICoreWebView2ObjectCollectionView> objects;
    if (FAILED(withObjects->get_AdditionalObjects(&objects)) || !objects) return;
    UINT total = 0;
    objects->get_Count(&total);
    std::wstring paths;
    for (UINT index = 0; index < total; ++index) {
        ComPtr<IUnknown> object;
        ComPtr<ICoreWebView2File> file;
        if (FAILED(objects->GetValueAtIndex(index, &object)) || !object || FAILED(object.As(&file))) continue;
        wchar_t* raw = nullptr;
        file->get_Path(&raw);
        const auto path = takeString(raw);
        const DWORD attributes = GetFileAttributesW(path.c_str());
        if (attributes == INVALID_FILE_ATTRIBUTES) continue;
        paths += (attributes & FILE_ATTRIBUTE_DIRECTORY) ? L"folder\n" : L"file\n";
        paths += path + L"\n";
    }
    post(L"filesDropped", paths);
}

void Window::closeDetail(std::wstring_view comment, std::wstring_view deleted) {
    const auto keepAlive = shared_from_this();
    if (ready) {
        const auto key = dataScope + L"\n" + task;
        if (comment.empty()) app.drafts.erase(key);
        else app.drafts[key] = comment;
    }
    closing = true;
    DestroyWindow(hwnd);
    if (app.main->hwnd) {
        EnableWindow(app.main->hwnd, TRUE);
        SetForegroundWindow(app.main->hwnd);
        app.main->post(L"detailClosed", deleted);
    }
    app.detail.reset();
    if (app.quitting) app.requestQuit();
}

void Window::showBrowser() {
    if (detail() || app.showOnReady) ShowWindow(hwnd, SW_SHOWNORMAL);
    if (controller) controller->put_IsVisible(TRUE);
}

void Window::message(ICoreWebView2WebMessageReceivedEventArgs* args) {
    wchar_t* raw = nullptr;
    args->get_Source(&raw);
    const auto source = takeString(raw);
    if (!source.starts_with(localRoot)) return;
    raw = nullptr;
    if (FAILED(args->TryGetWebMessageAsString(&raw))) return;
    const auto text = takeString(raw);
    const auto [id, command] = splitLine(text);
    const auto [action, payload] = splitLine(command);
    const auto [databaseAction, currentPath] = splitLine(payload);
    if (id.size() > 12 || id.find_first_not_of(L"0123456789") != id.npos || text.size() > 50000) return;

    if (action == L"initialize") {
        post(id, TTM_VERSION_WIDE);
    } else if (!detail() && action == L"fitInitialWidth") {
        if (!fitted) fit(dimension(payload), 0);
        post(id);
    } else if (!detail() && action == L"fitInitialHeight") {
        if (!fitted) fit(0, dimension(payload));
        fitted = ready = true;
        showBrowser();
        post(id);
    } else if (action == L"loadFailed" || (detail() && action == L"fitDetailHeight")) {
        loadFailed = action == L"loadFailed";
        if (!loadFailed) fit(0, dimension(payload));
        ready = true;
        showBrowser();
        post(id);
    } else if (!detail() && action == L"openTaskDetail") {
        const auto [taskId, scope] = splitLine(payload);
        if (!taskId.empty() && taskId.size() <= 300 && taskId.find_first_not_of(
            L"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_.!~*'()%") == taskId.npos)
            app.openDetail(std::wstring(taskId), std::wstring(scope));
    } else if (detail() && action == L"getCommentDraft") {
        const auto item = app.drafts.find(dataScope + L"\n" + task);
        post(id, item == app.drafts.end() ? L"" : item->second);
    } else if (detail() && action == L"finishDetailClose") {
        const auto weak = weak_from_this();
        defer([weak, comment = std::wstring(payload)] {
            if (const auto window = weak.lock()) window->closeDetail(comment);
        });
    } else if (detail() && action == L"finishTaskDelete") {
        const auto [result, comment] = splitLine(payload);
        const auto weak = weak_from_this();
        defer([weak, result = std::wstring(result), comment = std::wstring(comment)] {
            if (const auto window = weak.lock()) window->closeDetail(comment, result);
        });
    } else if (action == L"chooseFile" || action == L"chooseFolder" ||
               (action == L"chooseDatabase" && (databaseAction == L"open" || databaseAction == L"create"))) {
        const auto weak = weak_from_this();
        defer([weak, reply = std::wstring(id), save = databaseAction == L"create",
               folder = action == L"chooseFolder", db = action == L"chooseDatabase",
               directory = fs::path(currentPath).parent_path()] {
            if (const auto window = weak.lock()) {
                const auto path = choosePath(window->hwnd, save, folder, db, {}, directory);
                window->post(reply, path);
            }
        });
    } else if (action == L"dropFiles") {
        receiveFiles(args);
    }
}

LRESULT CALLBACK Window::proc(HWND hwnd, UINT message, WPARAM wparam, LPARAM lparam) {
    if (message == WM_NCCREATE) {
        const auto* create = reinterpret_cast<CREATESTRUCTW*>(lparam);
        SetWindowLongPtrW(hwnd, GWLP_USERDATA, reinterpret_cast<LONG_PTR>(create->lpCreateParams));
    }
    const auto window = reinterpret_cast<Window*>(GetWindowLongPtrW(hwnd, GWLP_USERDATA));
    if (!window) return DefWindowProcW(hwnd, message, wparam, lparam);
    if (!window->detail() && window->app.taskbarCreated && message == window->app.taskbarCreated && window->app.resident) {
        window->app.trayAdded = false;
        if (!window->app.addTray()) {
            window->app.showMain();
            window->app.error(L"通知領域にアイコンを再登録できませんでした。");
        }
        return 0;
    }
    switch (message) {
    case activateMessage:
        if (!window->detail()) window->app.showMain();
        return 0;
    case trayMessage:
        if (lparam == WM_RBUTTONUP || lparam == WM_CONTEXTMENU) window->app.showTrayMenu();
        else if (lparam == WM_LBUTTONDBLCLK) window->app.showMain();
        return 0;
    case WM_HOTKEY:
        if (wparam == quickHotkey && window->app.quick) window->app.quick->show();
        return 0;
    case WM_SETTINGCHANGE:
    case WM_THEMECHANGED:
        window->updateTitleTheme(hwnd);
        break;
    case WM_INITMENUPOPUP:
        if (!window->detail() && reinterpret_cast<HMENU>(wparam) == GetSystemMenu(hwnd, FALSE))
            window->updateAlwaysOnTopMenu();
        break;
    case WM_SYSCOMMAND:
        if (!window->detail()) {
            switch (wparam & 0xFFF0) {
            case alwaysOnTopCommand: window->toggleAlwaysOnTop(); return 0;
            case quickAddCommand:
                if (window->app.quick) window->app.quick->show();
                return 0;
            case residentCommand: window->app.setResident(!window->app.resident); return 0;
            case startupCommand: window->app.toggleStartup(); return 0;
            case hotkeyCommand: window->app.toggleHotkey(); return 0;
            }
        }
        break;
    case WM_SIZE:
        window->resizeBrowser();
        return 0;
    case WM_DPICHANGED: {
        const auto* area = reinterpret_cast<RECT*>(lparam);
        SetWindowPos(hwnd, nullptr, area->left, area->top, area->right - area->left, area->bottom - area->top,
                     SWP_NOZORDER | SWP_NOACTIVATE);
        return 0;
    }
    case WM_GETMINMAXINFO: {
        auto* info = reinterpret_cast<MINMAXINFO*>(lparam);
        const auto dpi = int(GetDpiForWindow(hwnd));
        if (dpi) {
            RECT size{0, 0, MulDiv(window->detail() ? 420 : 320, dpi, 96), MulDiv(300, dpi, 96)};
            AdjustWindowRectExForDpi(&size, WS_OVERLAPPEDWINDOW, FALSE,
                window->detail() ? WS_EX_DLGMODALFRAME : 0, dpi);
            const auto area = workArea(hwnd);
            info->ptMinTrackSize.x = std::min(size.right - size.left, area.right - area.left);
            info->ptMinTrackSize.y = std::min(size.bottom - size.top, area.bottom - area.top);
        }
        return 0;
    }
    case WM_CLOSE:
        if (window->detail() && !window->closing) {
            if (window->ready && !window->loadFailed) window->post(L"closeRequested");
            else window->closeDetail({});
            return 0;
        }
        if (!window->detail() && window->app.resident && window->app.trayAdded && !window->app.quitting) {
            ShowWindow(hwnd, SW_HIDE);
            return 0;
        }
        break;
    case WM_DESTROY:
        if (!window->detail()) {
            window->app.removeResident();
            RemovePropW(hwnd, instanceProperty);
        }
        KillTimer(hwnd, requestTimer);
        for (auto& request : window->requests) request.deferral->Complete();
        window->requests.clear();
        if (window->controller) window->controller->Close();
        window->view.Reset();
        window->controller.Reset();
        if (!window->detail()) PostQuitMessage(0);
        return 0;
    case WM_NCDESTROY:
        window->hwnd = nullptr;
        SetWindowLongPtrW(hwnd, GWLP_USERDATA, 0);
        break;
    case WM_TIMER:
        if (!window->detail() && wparam == startupTimer) window->app.pollStartup();
        if (wparam == requestTimer) window->pollRequests();
        return 0;
    case runDeferred: {
        const auto action = window->deferred.extract(wparam);
        if (action) action.mapped()();
        return 0;
    }
    }
    return DefWindowProcW(hwnd, message, wparam, lparam);
}

int run(HINSTANCE instance) {
    int argc = 0;
    const std::unique_ptr<wchar_t*, decltype(&LocalFree)> args(
        CommandLineToArgvW(GetCommandLineW(), &argc), &LocalFree);
    if (!args) return 1;
    std::optional<fs::path> explicitPath;
    bool demo = false;
    bool startup = false;
    for (int i = 1; i < argc; ++i) {
        const std::wstring_view argument(args.get()[i]);
        if (argument == L"--demo") demo = true;
        else if (argument == L"--startup") startup = true;
        else if (argument == L"--db" && i + 1 < argc) explicitPath = args.get()[++i];
        else {
            MessageBoxW(nullptr, L"起動オプションは --demo または --db <SQLite ファイル> です。", L"ToDoTaskManager", MB_OK);
            return 2;
        }
    }
    if ((demo && explicitPath) || (startup && (demo || explicitPath))) {
        MessageBoxW(nullptr, L"--demo、--db、--startup は同時に指定できません。", L"ToDoTaskManager", MB_OK);
        return 2;
    }
    std::wstring executable(32768, L'\0');
    const auto length = GetModuleFileNameW(nullptr, executable.data(), DWORD(executable.size()));
    if (!length || length == executable.size()) return 1;
    executable.resize(length);
    const bool normal = !demo && !explicitPath;
    const fs::path directory = fs::path(executable).parent_path();
    const std::unique_ptr<void, decltype(&CloseHandle)> instanceMutex(
        normal ? CreateMutexW(nullptr, FALSE, L"Local\\ToDoTaskManager.Normal.Instance") : nullptr, &CloseHandle);
    if (normal && !instanceMutex) {
        MessageBoxW(nullptr, L"アプリの起動状態を確認できませんでした。", L"ToDoTaskManager", MB_OK | MB_ICONERROR);
        return 1;
    }
    if (normal && GetLastError() == ERROR_ALREADY_EXISTS) {
        if (startup) return 0;
        for (int attempt = 0; attempt < 50; ++attempt) {
            HWND candidate = nullptr;
            while ((candidate = FindWindowExW(nullptr, candidate, windowClass, nullptr))) {
                if (GetPropW(candidate, instanceProperty)) {
                    DWORD process = 0;
                    GetWindowThreadProcessId(candidate, &process);
                    AllowSetForegroundWindow(process);
                    if (PostMessageW(candidate, activateMessage, 0, 0)) return 0;
                }
            }
            Sleep(100);
        }
        MessageBoxW(nullptr, L"起動中の ToDoTaskManager を表示できませんでした。", L"ToDoTaskManager", MB_OK | MB_ICONWARNING);
        return 1;
    }
    fs::path profileDirectory = directory;
    if (normal) {
        try { profileDirectory = ttm::profileDirectory(directory); }
        catch (...) {
            MessageBoxW(nullptr, L"ユーザーの保存フォルダーを開けませんでした。", L"ToDoTaskManager", MB_OK | MB_ICONERROR);
            return 1;
        }
    }
    App app(instance, directory, profileDirectory, std::move(explicitPath), demo, normal, startup);
    if (startup && (!app.resident || !app.readStartup())) return 0;
    WNDCLASSEXW descriptor{};
    descriptor.cbSize = sizeof(descriptor);
    descriptor.hInstance = instance;
    descriptor.lpszClassName = windowClass;
    descriptor.lpfnWndProc = Window::proc;
    descriptor.hCursor = LoadCursorW(nullptr, IDC_ARROW);
    descriptor.hIcon = LoadIconW(instance, MAKEINTRESOURCEW(IDI_APP));
    descriptor.hbrBackground = GetSysColorBrush(COLOR_WINDOW);
    if (!RegisterClassExW(&descriptor)) return 1;
    app.main = std::make_shared<Window>(app);
    if (!app.main->create(nullptr)) return 1;
    if (normal && !SetPropW(app.main->hwnd, instanceProperty, reinterpret_cast<HANDLE>(1))) {
        DestroyWindow(app.main->hwnd);
        return 1;
    }
    app.initializeQuick();
    app.initializeResident();
    app.deadline = GetTickCount64() + 20000;
    SetTimer(app.main->hwnd, startupTimer, 100, nullptr);
    const auto profile = app.profile / L"webview-data";
    const auto created = CreateCoreWebView2EnvironmentWithOptions(nullptr, profile.c_str(), nullptr,
        Callback<ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler>(
            [&app](HRESULT error, ICoreWebView2Environment* environment) -> HRESULT {
                if (!app.main->hwnd) return S_OK;
                if (FAILED(error) || !environment) {
                    app.fail(L"Microsoft Edge WebView2 Runtime を起動できませんでした。");
                } else {
                    app.environment = environment;
                    app.main->createBrowser();
                }
                return S_OK;
            }).Get());
    if (FAILED(created)) {
        app.fail(L"Microsoft Edge WebView2 Runtime を起動できませんでした。");
        return 1;
    }
    MSG message{};
    while (GetMessageW(&message, nullptr, 0, 0) > 0) {
        if (app.quick && app.quick->preTranslate(message)) continue;
        TranslateMessage(&message);
        DispatchMessageW(&message);
    }
    return 0;
}
} // namespace

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE, PWSTR, int) {
    if (FAILED(OleInitialize(nullptr))) return 1;
    const int result = run(instance);
    OleUninitialize();
    return result;
}
