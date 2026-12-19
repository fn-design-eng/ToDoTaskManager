#include "quick_add.hpp"

#include <dwmapi.h>
#include <algorithm>
#include <chrono>
#include <utility>

namespace ttm {
namespace {
constexpr wchar_t className[] = L"ToDoTaskManagerQuickAdd";
constexpr UINT_PTR saveTimer = 1, loadTimer = 2;
constexpr int editId = 101, openId = 102, comboId = 103;
constexpr char unassigned[] = "__unassigned__";
int scale(HWND hwnd, int value) { return MulDiv(value, int(GetDpiForWindow(hwnd)), 96); }

struct Palette {
    COLORREF background, field, text, secondary, border, accent, accentHover, onAccent, hover;
};
Palette palette(bool dark, bool contrast) {
    if (contrast) return {GetSysColor(COLOR_WINDOW), GetSysColor(COLOR_WINDOW),
        GetSysColor(COLOR_WINDOWTEXT), GetSysColor(COLOR_WINDOW), GetSysColor(COLOR_WINDOWTEXT),
        GetSysColor(COLOR_HIGHLIGHT), GetSysColor(COLOR_HIGHLIGHT), GetSysColor(COLOR_HIGHLIGHTTEXT),
        GetSysColor(COLOR_WINDOW)};
    if (dark) return {RGB(32,32,32), RGB(36,36,36), RGB(232,232,232), RGB(36,36,36),
        RGB(74,74,74), RGB(115,188,158), RGB(135,201,170), RGB(20,35,27), RGB(52,52,52)};
    return {RGB(250,250,250), RGB(255,255,255), RGB(41,41,41), RGB(255,255,255),
        RGB(214,214,214), RGB(85,85,85), RGB(63,63,63), RGB(255,255,255), RGB(238,238,238)};
}
} // namespace

QuickAdd::QuickAdd(HINSTANCE instance, Load load, Save save, std::function<void()> saved,
                   std::function<void()> openMain)
    : instance_(instance), load_(std::move(load)), save_(std::move(save)),
      saved_(std::move(saved)), openMain_(std::move(openMain)) {}

QuickAdd::~QuickAdd() {
    if (hwnd_) DestroyWindow(hwnd_);
    if (font_) DeleteObject(font_);
    if (background_) DeleteObject(background_);
    if (field_) DeleteObject(field_);
}

bool QuickAdd::create() {
    WNDCLASSEXW descriptor{sizeof(descriptor)};
    descriptor.hInstance = instance_;
    descriptor.lpfnWndProc = proc;
    descriptor.lpszClassName = className;
    descriptor.hCursor = LoadCursorW(nullptr, IDC_ARROW);
    if (!RegisterClassExW(&descriptor) && GetLastError() != ERROR_CLASS_ALREADY_EXISTS) return false;
    return CreateWindowExW(WS_EX_TOOLWINDOW | WS_EX_TOPMOST | WS_EX_CONTROLPARENT, className, L"クイック追加",
        WS_CAPTION | WS_SYSMENU, CW_USEDEFAULT, CW_USEDEFAULT, 420, 205,
        nullptr, nullptr, instance_, this) != nullptr;
}

void QuickAdd::show() {
    if (!hwnd_ && !create()) {
        MessageBoxW(nullptr, L"クイック追加の画面を開けませんでした。", L"ToDoTaskManager", MB_OK | MB_ICONERROR);
        return;
    }
    if (!pending_.valid()) {
        error_.clear();
        load();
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
    const bool dropped = SendMessageW(combo_, CB_GETDROPPEDSTATE, 0, 0) != 0;
    if (message.message == WM_KEYDOWN && !dropped) {
        if (message.wParam == VK_ESCAPE) { close(); return true; }
        if (message.wParam == VK_RETURN) {
            if (GetFocus() == open_) SendMessageW(hwnd_, WM_COMMAND, MAKEWPARAM(openId, BN_CLICKED), reinterpret_cast<LPARAM>(open_));
            else submit();
            return true;
        }
    }
    return IsDialogMessageW(hwnd_, &message) != 0;
}

void QuickAdd::updateTheme() {
    HIGHCONTRASTW contrast{sizeof(contrast)};
    highContrast_ = SystemParametersInfoW(SPI_GETHIGHCONTRAST, sizeof(contrast), &contrast, 0)
        && (contrast.dwFlags & HCF_HIGHCONTRASTON);
    dark_ = !highContrast_ && systemTheme() == "dark";
    const auto colors = palette(dark_, highContrast_);
    if (background_) DeleteObject(background_);
    if (field_) DeleteObject(field_);
    background_ = CreateSolidBrush(colors.background);
    field_ = CreateSolidBrush(colors.field);
    const BOOL dark = dark_;
    constexpr auto attribute = static_cast<DWMWINDOWATTRIBUTE>(20);
    constexpr auto legacyAttribute = static_cast<DWMWINDOWATTRIBUTE>(19);
    if (FAILED(DwmSetWindowAttribute(hwnd_, attribute, &dark, sizeof(dark))))
        DwmSetWindowAttribute(hwnd_, legacyAttribute, &dark, sizeof(dark));
    RedrawWindow(hwnd_, nullptr, nullptr, RDW_INVALIDATE | RDW_ERASE | RDW_ALLCHILDREN);
}

void QuickAdd::updateControls() {
    const bool idle = !pending_.valid();
    EnableWindow(edit_, idle);
    EnableWindow(combo_, idle && ready_);
    EnableWindow(submit_, idle && ready_ && !needsChoice_);
}

void QuickAdd::load() {
    if (loading_.valid() || pending_.valid()) return;
    ready_ = false;
    updateControls();
    SetWindowTextW(status_, L"分類を読み込み中…");
    if (!SetTimer(hwnd_, loadTimer, 100, nullptr)) {
        SetWindowTextW(status_, L"分類を読み込めませんでした。画面を開き直してください。");
        return;
    }
    try {
        loading_ = load_();
        if (!loading_.valid()) throw std::runtime_error("load");
    } catch (...) {
        KillTimer(hwnd_, loadTimer);
        SetWindowTextW(status_, L"分類を読み込めませんでした。画面を開き直してください。");
    }
}

void QuickAdd::finishLoad() {
    if (!loading_.valid() || loading_.wait_for(std::chrono::seconds(0)) != std::future_status::ready) return;
    KillTimer(hwnd_, loadTimer);
    try {
        const auto reply = loading_.get();
        if (reply.status != 200 || !reply.body.contains("storage") ||
            reply.body.at("storage").value("recovery", true)) throw std::runtime_error("storage");
        const auto path = reply.body.at("storage").at("path").get<std::string>();
        if (path.empty()) throw std::runtime_error("path");
        std::vector<Choice> choices{{unassigned, L"未分類"}};
        for (const auto& p : reply.body.at("projects")) {
            const auto key = p.at("id").get<std::string>();
            if (key == unassigned || p.at("archived").get<bool>()) continue;
            choices.push_back({key, widen(p.at("name").get<std::string>())});
        }
        const auto& order = reply.body.at("ui_settings").at("project_order");
        auto rank = [&order](const std::string& key) {
            const auto it = std::find(order.begin(), order.end(), Json(key));
            return std::distance(order.begin(), it);
        };
        std::stable_sort(choices.begin(), choices.end(), [&](const Choice& a, const Choice& b) {
            return rank(a.id) < rank(b.id);
        });
        if (selectedPath_.empty()) selectedPath_ = path;
        if (selectedPath_ != path) {
            if (GetWindowTextLengthW(edit_) || selectedId_ != unassigned) needsChoice_ = true;
            else { selectedPath_ = path; needsChoice_ = false; }
        }
        auto found = std::find_if(choices.begin(), choices.end(), [&](const Choice& c) { return c.id == selectedId_; });
        if (found == choices.end()) needsChoice_ = true;
        storagePath_ = path;
        choices_ = std::move(choices);
        SendMessageW(combo_, CB_RESETCONTENT, 0, 0);
        int selection = -1;
        for (std::size_t i = 0; i < choices_.size(); ++i) {
            SendMessageW(combo_, CB_ADDSTRING, 0, reinterpret_cast<LPARAM>(choices_[i].name.c_str()));
            if (choices_[i].id == selectedId_) selection = int(i);
        }
        if (selection < 0) {
            choices_.push_back({"", L"選択した分類は利用できません"});
            selection = int(choices_.size() - 1);
            SendMessageW(combo_, CB_ADDSTRING, 0, reinterpret_cast<LPARAM>(choices_.back().name.c_str()));
        }
        SendMessageW(combo_, CB_SETCURSEL, selection, 0);
        ready_ = true;
        SetWindowTextW(status_, needsChoice_ ? L"保存先または分類が変わりました。分類を選び直してください。" : error_.c_str());
    } catch (...) {
        ready_ = false;
        SetWindowTextW(status_, L"保存先を確認できません。画面を開き直してください。");
    }
    updateControls();
}

void QuickAdd::submit() {
    if (pending_.valid() || !ready_ || needsChoice_) return;
    const int length = GetWindowTextLengthW(edit_);
    std::wstring title(std::size_t(length) + 1, L'\0');
    GetWindowTextW(edit_, title.data(), int(title.size()));
    title.resize(std::size_t(length));
    const auto first = title.find_first_not_of(L" \t\r\n");
    if (first == title.npos) { SetFocus(edit_); return; }
    title = title.substr(first, title.find_last_not_of(L" \t\r\n") - first + 1);
    if (!SetTimer(hwnd_, saveTimer, 100, nullptr)) {
        SetWindowTextW(status_, L"保存処理を開始できませんでした。");
        return;
    }
    try {
        pending_ = save_(std::move(title), selectedId_, selectedPath_);
        if (!pending_.valid()) throw std::runtime_error("save");
        updateControls();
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
        if (!success && reply.body.contains("error") && reply.body.at("error").is_string())
            error = widen(reply.body.at("error").get<std::string>());
    } catch (...) {}
    if (success) {
        SetWindowTextW(edit_, L"");
        selectedId_ = unassigned;
        selectedPath_.clear();
        ready_ = false;
        needsChoice_ = false;
        SetWindowTextW(status_, L"");
        close();
        if (saved_) saved_();
    } else {
        ready_ = false;
        error_ = error;
        SetWindowTextW(status_, error.c_str());
    }
    updateControls();
    if (!success) {
        if (IsWindowVisible(hwnd_)) SetFocus(edit_);
        load();
    }
}

void QuickAdd::drawButton(const DRAWITEMSTRUCT& item) {
    const auto colors = palette(dark_, highContrast_);
    const bool primary = item.hwndItem == submit_;
    const bool disabled = (item.itemState & ODS_DISABLED) != 0;
    const bool pressed = (item.itemState & ODS_SELECTED) != 0;
    const bool hot = (item.itemState & ODS_HOTLIGHT) != 0;
    COLORREF fill = primary && !disabled ? (pressed || hot ? colors.accentHover : colors.accent)
                                        : (pressed || hot ? colors.hover : colors.secondary);
    COLORREF border = primary && !disabled ? fill : colors.border;
    COLORREF ink = primary && !disabled ? colors.onAccent : colors.text;
    if (disabled) ink = highContrast_ ? GetSysColor(COLOR_GRAYTEXT) : (dark_ ? RGB(170,170,170) : RGB(116,116,116));
    const auto dc = item.hDC;
    const auto brush = CreateSolidBrush(fill);
    const auto pen = CreatePen(PS_SOLID, 1, border);
    const auto oldBrush = SelectObject(dc, brush);
    const auto oldPen = SelectObject(dc, pen);
    RECT r = item.rcItem;
    RoundRect(dc, r.left, r.top, r.right, r.bottom, scale(hwnd_, 16), scale(hwnd_, 16));
    SelectObject(dc, oldPen);
    SelectObject(dc, oldBrush);
    DeleteObject(pen);
    DeleteObject(brush);
    wchar_t label[64]{};
    GetWindowTextW(item.hwndItem, label, 64);
    const auto oldFont = SelectObject(dc, font_ ? font_ : GetStockObject(DEFAULT_GUI_FONT));
    SetBkMode(dc, TRANSPARENT);
    SetTextColor(dc, ink);
    DrawTextW(dc, label, -1, &r, DT_CENTER | DT_VCENTER | DT_SINGLELINE);
    if ((item.itemState & ODS_FOCUS) && !(item.itemState & ODS_NOFOCUSRECT)) {
        InflateRect(&r, -scale(hwnd_, 4), -scale(hwnd_, 4));
        DrawFocusRect(dc, &r);
    }
    SelectObject(dc, oldFont);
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
        font_ = CreateFontW(-scale(hwnd_, 14), 0, 0, 0, FW_NORMAL, FALSE, FALSE, FALSE,
            DEFAULT_CHARSET, OUT_DEFAULT_PRECIS, CLIP_DEFAULT_PRECIS, CLEARTYPE_QUALITY,
            DEFAULT_PITCH | FF_DONTCARE, L"Segoe UI");
        auto control = [this](const wchar_t* type, const wchar_t* label, DWORD style,
                              DWORD exStyle, int x, int y, int width, int height, int id) {
            const auto child = CreateWindowExW(exStyle, type, label, WS_CHILD | WS_VISIBLE | style,
                scale(hwnd_, x), scale(hwnd_, y), scale(hwnd_, width), scale(hwnd_, height),
                hwnd_, reinterpret_cast<HMENU>(INT_PTR(id)), instance_, nullptr);
            if (child) SendMessageW(child, WM_SETFONT,
                reinterpret_cast<WPARAM>(font_ ? font_ : GetStockObject(DEFAULT_GUI_FONT)), TRUE);
            return child;
        };
        const auto titleLabel = control(L"STATIC", L"&タスク名", SS_LEFT | WS_GROUP, 0, 16, 12, 380, 20, 0);
        edit_ = control(L"EDIT", L"", WS_TABSTOP | ES_AUTOHSCROLL, WS_EX_CLIENTEDGE, 16, 34, 388, 29, editId);
        const auto projectLabel = control(L"STATIC", L"&追加先", SS_LEFT | WS_GROUP, 0, 16, 70, 380, 20, 0);
        combo_ = control(L"COMBOBOX", L"", WS_TABSTOP | CBS_DROPDOWNLIST | WS_VSCROLL,
            0, 16, 92, 388, 220, comboId);
        open_ = control(L"BUTTON", L"本体を開く", WS_TABSTOP | BS_OWNERDRAW, 0, 196, 130, 110, 34, openId);
        submit_ = control(L"BUTTON", L"追加", WS_TABSTOP | BS_OWNERDRAW, 0, 314, 130, 90, 34, IDOK);
        status_ = control(L"STATIC", L"", SS_LEFT, 0, 16, 171, 388, 38, 0);
        if (!titleLabel || !edit_ || !projectLabel || !combo_ || !open_ || !submit_ || !status_) return -1;
        SendMessageW(edit_, EM_SETLIMITTEXT, 300, 0);
        updateTheme();
        updateControls();
        RECT size{0, 0, scale(hwnd_, 420), scale(hwnd_, 214)};
        AdjustWindowRectExForDpi(&size, WS_CAPTION | WS_SYSMENU, FALSE,
            WS_EX_TOOLWINDOW | WS_EX_TOPMOST | WS_EX_CONTROLPARENT, GetDpiForWindow(hwnd_));
        POINT cursor{};
        GetCursorPos(&cursor);
        MONITORINFO monitor{sizeof(monitor)};
        GetMonitorInfoW(MonitorFromPoint(cursor, MONITOR_DEFAULTTONEAREST), &monitor);
        const auto width = size.right - size.left, height = size.bottom - size.top;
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
        if (LOWORD(wparam) == comboId &&
            (HIWORD(wparam) == CBN_SELENDOK ||
             (HIWORD(wparam) == CBN_SELCHANGE && !SendMessageW(combo_, CB_GETDROPPEDSTATE, 0, 0)))) {
            const auto index = SendMessageW(combo_, CB_GETCURSEL, 0, 0);
            if (ready_ && index >= 0 && std::size_t(index) < choices_.size() && !choices_[index].id.empty()) {
                selectedId_ = choices_[index].id;
                selectedPath_ = storagePath_;
                needsChoice_ = false;
                error_.clear();
                SetWindowTextW(status_, L"");
                updateControls();
            }
            return 0;
        }
        if (LOWORD(wparam) == IDCANCEL) { close(); return 0; }
        break;
    case WM_DRAWITEM: {
        const auto* item = reinterpret_cast<DRAWITEMSTRUCT*>(lparam);
        if (item && (item->hwndItem == submit_ || item->hwndItem == open_)) {
            drawButton(*item);
            return TRUE;
        }
        break;
    }
    case WM_TIMER:
        if (wparam == saveTimer) { finishSave(); return 0; }
        if (wparam == loadTimer) { finishLoad(); return 0; }
        break;
    case WM_CLOSE:
        close();
        return 0;
    case WM_SETTINGCHANGE:
    case WM_THEMECHANGED:
    case WM_SYSCOLORCHANGE:
        updateTheme();
        break;
    case WM_CTLCOLORSTATIC:
    case WM_CTLCOLOREDIT:
    case WM_CTLCOLORLISTBOX: {
        const auto colors = palette(dark_, highContrast_);
        const auto dc = reinterpret_cast<HDC>(wparam);
        const bool field = message != WM_CTLCOLORSTATIC || reinterpret_cast<HWND>(lparam) == combo_;
        SetTextColor(dc, colors.text);
        SetBkColor(dc, field ? colors.field : colors.background);
        return reinterpret_cast<LRESULT>(field ? field_ : background_);
    }
    case WM_ERASEBKGND: {
        RECT area{};
        GetClientRect(hwnd_, &area);
        if (background_) FillRect(reinterpret_cast<HDC>(wparam), &area, background_);
        return 1;
    }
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
