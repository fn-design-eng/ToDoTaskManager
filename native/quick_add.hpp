#pragma once

#include <windows.h>

#include "api.hpp"

#include <functional>
#include <future>

namespace ttm {
class QuickAdd {
public:
    using Save = std::function<std::future<ApiReply>(std::wstring)>;

    QuickAdd(HINSTANCE instance, Save save, std::function<void()> saved, std::function<void()> openMain);
    ~QuickAdd();
    QuickAdd(const QuickAdd&) = delete;
    QuickAdd& operator=(const QuickAdd&) = delete;

    void show();
    void close();
    bool preTranslate(MSG& message);

private:
    static LRESULT CALLBACK proc(HWND hwnd, UINT message, WPARAM wparam, LPARAM lparam);
    LRESULT handle(UINT message, WPARAM wparam, LPARAM lparam);
    bool create();
    void submit();
    void finishSave();
    void updateTheme();

    HINSTANCE instance_;
    Save save_;
    std::function<void()> saved_;
    std::function<void()> openMain_;
    HWND hwnd_ = nullptr;
    HWND edit_ = nullptr;
    HWND submit_ = nullptr;
    HWND open_ = nullptr;
    HWND status_ = nullptr;
    HBRUSH background_ = nullptr;
    HBRUSH field_ = nullptr;
    bool dark_ = false;
    std::future<ApiReply> pending_;
};
} // namespace ttm
