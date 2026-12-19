#pragma once

#include <windows.h>
#include "api.hpp"
#include <functional>
#include <future>
#include <vector>

namespace ttm {
class QuickAdd {
public:
    using Load = std::function<std::future<ApiReply>()>;
    using Save = std::function<std::future<ApiReply>(std::wstring, std::string, std::string)>;
    QuickAdd(HINSTANCE instance, Load load, Save save, std::function<void()> saved, std::function<void()> openMain);
    ~QuickAdd();
    QuickAdd(const QuickAdd&) = delete;
    QuickAdd& operator=(const QuickAdd&) = delete;
    void show();
    void close();
    bool preTranslate(MSG& message);

private:
    struct Choice { std::string id; std::wstring name; };
    static LRESULT CALLBACK proc(HWND hwnd, UINT message, WPARAM wparam, LPARAM lparam);
    LRESULT handle(UINT message, WPARAM wparam, LPARAM lparam);
    bool create();
    void load();
    void finishLoad();
    void submit();
    void finishSave();
    void updateTheme();
    void updateControls();
    void drawButton(const DRAWITEMSTRUCT& item);
    void drawChoice(const DRAWITEMSTRUCT& item);
    void drawCombo(HDC dc);
    void drawEditFrame(HDC dc);
    void setStatus(const std::wstring& text);
    void resizeForStatus();
    int unit(int value) const { return MulDiv(value, layoutDpi_, 96); }
    RECT editFrame() const { return {unit(16), unit(36), unit(404), unit(74)}; }
    void updateLayout();
    static LRESULT CALLBACK comboProc(HWND hwnd, UINT message, WPARAM wparam, LPARAM lparam);

    HINSTANCE instance_;
    Load load_;
    Save save_;
    std::function<void()> saved_, openMain_;
    HWND hwnd_ = nullptr, edit_ = nullptr, combo_ = nullptr, submit_ = nullptr, open_ = nullptr, status_ = nullptr;
    HWND titleLabel_ = nullptr, projectLabel_ = nullptr;
    int layoutDpi_ = 96;
    HFONT font_ = nullptr;
    HBRUSH background_ = nullptr, field_ = nullptr;
    WNDPROC comboOriginal_ = nullptr;
    ULONGLONG loadStarted_ = 0, saveStarted_ = 0;
    bool dark_ = false, highContrast_ = false, ready_ = false, needsChoice_ = false;
    std::string storagePath_, selectedId_ = "__unassigned__", selectedPath_;
    std::wstring error_;
    std::vector<Choice> choices_;
    std::future<ApiReply> loading_, pending_;
};
} // namespace ttm
