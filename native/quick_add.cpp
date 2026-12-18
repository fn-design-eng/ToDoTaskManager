#include "quick_add.hpp"

#include <dwmapi.h>

#include <algorithm>
#include <chrono>
#include <utility>

namespace ttm {
namespace {
constexpr wchar_t className[] = L"ToDoTaskManagerQuickAdd";
constexpr UINT_PTR saveTimer = 1;
constexpr int editId = 101;
constexpr int openId = 102;

int scale(HWND hwnd, int value) {
    return MulDiv(value, int(GetDpiForWindow(hwnd)), 96);
}
} // namespace

QuickAdd::QuickAdd(HINSTANCE instance, Save save, std::function<void()> saved, std::function<void()> openMain)
    : instance_(instance), save_(std::move(save)), saved_(std::move(saved)), openMain_(std::move(openMain)),
      background_(CreateSolidBrush(RGB(32, 32, 32))), field_(CreateSolidBrush(RGB(48, 48, 48))) {}

QuickAdd::~QuickAdd() {
    if (hwnd_) DestroyWindow(hwnd_);
    if (background_) DeleteObject(background_);
    if (field_) DeleteObject(field_);
}

bool QuickAdd::create() {
    WNDCLASSEXW descriptor{sizeof(descriptor)};
    descriptor.hInstance = instance_;
    descriptor.lpfnWndProc = proc;
    descriptor.lpszClassName = className;
    descriptor.hCursor = LoadCursorW(nullptr, IDC_ARROW);
    descriptor.hbrBackground = GetSysColorBrush(COLOR_WINDOW);
    if (!RegisterClassExW(&descriptor) && GetLastError() != ERROR_CLASS_ALREADY_EXISTS) return false;
    return CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_TOPMOST, className, L"クイック追加",
        WS_CAPTION | WS_SYSMENU, CW_USEDEFAULT, CW_USEDEFAULT, 400, 160,
        nullptr, nullptr, instance_, this) != nullptr;
}

void QuickAdd::show() {
    if (!hwnd_ && !create()) {
        MessageBoxW(nullptr, L"クイック追加の画面を開けませんでした。", L"ToDoTaskManager", MB_OK | MB_ICONERROR);
        return;
    }
    ShowWindow(hwnd_, SW_SHOW);
    SetForegroundWindow(hwnd_);
    if (!pending_.valid()) SetFocus(edit_);
}

void QuickAdd::close() {
    if (hwnd_) ShowWindow(hwnd_, SW_HIDE);
}

bool QuickAdd::preTranslate(MSG& message) {
    if (!hwnd_ || !IsWindowVisible(hwnd_) || (message.hwnd != hwnd_ && !IsChild(hwnd_, message.hwnd)))
        return false;
    return IsDialogMessageW(hwnd_, &message) != 0;
}

void QuickAdd::updateTheme() {
    HIGHCONTRASTW contrast{sizeof(contrast)};
    const bool highContrast = SystemParametersInfoW(SPI_GETHIGHCONTRAST, sizeof(contrast), &contrast, 0)
        && (contrast.dwFlags & HCF_HIGHCONTRASTON);
    dark_ = !highContrast && systemTheme() == "dark";
    const BOOL dark = dark_;
    constexpr auto attribute = static_cast<DWMWINDOWATTRIBUTE>(20);
    constexpr auto legacyAttribute = static_cast<DWMWINDOWATTRIBUTE>(19);
    if (FAILED(DwmSetWindowAttribute(hwnd_, attribute, &dark, sizeof(dark))))
        DwmSetWindowAttribute(hwnd_, legacyAttribute, &dark, sizeof(dark));
    RedrawWindow(hwnd_, nullptr, nullptr, RDW_INVALIDATE | RDW_ERASE | RDW_ALLCHILDREN);
}

void QuickAdd::submit() {
    if (pending_.valid()) return;
    const int length = GetWindowTextLengthW(edit_);
    std::wstring title(std::size_t(length) + 1, L'\0');
    GetWindowTextW(edit_, title.data(), int(title.size()));
    title.resize(std::size_t(length));
    const auto first = title.find_first_not_of(L" \t\r\n");
    if (first == title.npos) {
        SetFocus(edit_);
        return;
    }
    title = title.substr(first, title.find_last_not_of(L" \t\r\n") - first + 1);
    if (!SetTimer(hwnd_, saveTimer, 100, nullptr)) {
        SetWindowTextW(status_, L"保存処理を開始できませんでした。");
        return;
    }
    try {
        pending_ = save_(std::move(title));
        if (!pending_.valid()) throw std::runtime_error("save");
        EnableWindow(edit_, FALSE);
        EnableWindow(submit_, FALSE);
        SetWindowTextW(status_, L"保存中…");
    } catch (...) {
        KillTimer(hwnd_, saveTimer);
        SetWindowTextW(status_, L"保存処理を開始できませんでした。");
    }
}

void QuickAdd::finishSave() {
    if (!pending_.valid() || pending_.wait_for(std::chrono::seconds(0)) != std::future_status::ready) return;
    KillTimer(hwnd_, saveTimer);
    bool success = false;
    std::wstring error = L"タスクを保存できませんでした。";
    try {
        const auto reply = pending_.get();
        success = reply.status >= 200 && reply.status < 300;
        if (!success && reply.body.contains("error") && reply.body["error"].is_string())
            error = widen(reply.body["error"].get<std::string>());
    } catch (...) {}
    EnableWindow(edit_, TRUE);
    EnableWindow(submit_, TRUE);
    if (success) {
        SetWindowTextW(edit_, L"");
        SetWindowTextW(status_, L"");
        close();
        if (saved_) saved_();
    } else {
        SetWindowTextW(status_, error.c_str());
        if (IsWindowVisible(hwnd_)) SetFocus(edit_);
    }
}

LRESULT CALLBACK QuickAdd::proc(HWND hwnd, UINT message, WPARAM wparam, LPARAM lparam) {
    if (message == WM_NCCREATE) {
        auto* create = reinterpret_cast<CREATESTRUCTW*>(lparam);
        auto* self = static_cast<QuickAdd*>(create->lpCreateParams);
        self->hwnd_ = hwnd;
        SetWindowLongPtrW(hwnd, GWLP_USERDATA, reinterpret_cast<LONG_PTR>(self));
    }
    auto* self = reinterpret_cast<QuickAdd*>(GetWindowLongPtrW(hwnd, GWLP_USERDATA));
    if (!self) return DefWindowProcW(hwnd, message, wparam, lparam);
    return self->handle(message, wparam, lparam);
}

LRESULT QuickAdd::handle(UINT message, WPARAM wparam, LPARAM lparam) {
    switch (message) {
    case WM_CREATE: {
        auto control = [this](const wchar_t* type, const wchar_t* label, DWORD style,
                              DWORD exStyle, int x, int y, int width, int height, int id) {
            const auto child = CreateWindowExW(exStyle, type, label, WS_CHILD | WS_VISIBLE | style,
                scale(hwnd_, x), scale(hwnd_, y), scale(hwnd_, width), scale(hwnd_, height),
                hwnd_, reinterpret_cast<HMENU>(INT_PTR(id)), instance_, nullptr);
            if (child) SendMessageW(child, WM_SETFONT, reinterpret_cast<WPARAM>(GetStockObject(DEFAULT_GUI_FONT)), TRUE);
            return child;
        };
        edit_ = control(L"EDIT", L"", WS_TABSTOP | ES_AUTOHSCROLL, WS_EX_CLIENTEDGE, 12, 12, 356, 28, editId);
        submit_ = control(L"BUTTON", L"追加", WS_TABSTOP | BS_DEFPUSHBUTTON, 0, 288, 49, 80, 28, IDOK);
        open_ = control(L"BUTTON", L"本体を開く", WS_TABSTOP | BS_PUSHBUTTON, 0, 12, 49, 100, 28, openId);
        status_ = control(L"STATIC", L"", SS_LEFT, 0, 12, 82, 356, 34, 0);
        if (!edit_ || !submit_ || !open_ || !status_) return -1;
        SendMessageW(edit_, EM_SETLIMITTEXT, 300, 0);
        updateTheme();
        RECT size{0, 0, scale(hwnd_, 380), scale(hwnd_, 120)};
        AdjustWindowRectExForDpi(&size, WS_CAPTION | WS_SYSMENU, FALSE, WS_EX_TOOLWINDOW | WS_EX_TOPMOST, GetDpiForWindow(hwnd_));
        POINT cursor{};
        GetCursorPos(&cursor);
        MONITORINFO monitor{sizeof(monitor)};
        GetMonitorInfoW(MonitorFromPoint(cursor, MONITOR_DEFAULTTONEAREST), &monitor);
        const auto width = size.right - size.left;
        const auto height = size.bottom - size.top;
        SetWindowPos(hwnd_, nullptr, monitor.rcWork.left + (monitor.rcWork.right - monitor.rcWork.left - width) / 2,
            monitor.rcWork.top + (monitor.rcWork.bottom - monitor.rcWork.top - height) / 2,
            width, height, SWP_NOZORDER | SWP_NOACTIVATE);
        return 0;
    }
    case WM_COMMAND:
        if (LOWORD(wparam) == IDOK && !HIWORD(wparam)) { submit(); return 0; }
        if (LOWORD(wparam) == openId && !HIWORD(wparam)) {
            close();
            if (openMain_) openMain_();
            return 0;
        }
        if (LOWORD(wparam) == IDCANCEL) { close(); return 0; }
        break;
    case WM_TIMER:
        if (wparam == saveTimer) { finishSave(); return 0; }
        break;
    case WM_CLOSE:
        close();
        return 0;
    case WM_SETTINGCHANGE:
    case WM_THEMECHANGED:
        updateTheme();
        break;
    case WM_CTLCOLORSTATIC:
    case WM_CTLCOLOREDIT:
        if (dark_) {
            const auto dc = reinterpret_cast<HDC>(wparam);
            const bool edit = message == WM_CTLCOLOREDIT;
            SetTextColor(dc, RGB(240, 240, 240));
            SetBkColor(dc, edit ? RGB(48, 48, 48) : RGB(32, 32, 32));
            return reinterpret_cast<LRESULT>(edit ? field_ : background_);
        }
        break;
    case WM_ERASEBKGND:
        if (dark_ && background_) {
            RECT area{};
            GetClientRect(hwnd_, &area);
            FillRect(reinterpret_cast<HDC>(wparam), &area, background_);
            return 1;
        }
        break;
    case WM_NCDESTROY: {
        const auto old = hwnd_;
        hwnd_ = nullptr;
        SetWindowLongPtrW(old, GWLP_USERDATA, 0);
        return DefWindowProcW(old, message, wparam, lparam);
    }
    }
    return DefWindowProcW(hwnd_, message, wparam, lparam);
}
} // namespace ttm
