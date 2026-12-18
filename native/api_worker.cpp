#include "api_worker.hpp"

#include <windows.h>
#include <objbase.h>
#include <shellapi.h>

namespace ttm {
namespace {
bool openInShell(std::string_view target) {
    const auto path = widen(target);
    const auto launched = ShellExecuteW(nullptr, L"open", path.c_str(), nullptr, nullptr, SW_SHOWNORMAL);
    return reinterpret_cast<INT_PTR>(launched) > 32;
}
} // namespace

ApiWorker::ApiWorker(fs::path appDirectory, std::optional<fs::path> explicitPath, bool demo,
                     std::optional<fs::path> legacyDirectory)
    : worker_(&ApiWorker::run, this, std::move(appDirectory), std::move(explicitPath), demo,
              std::move(legacyDirectory)) {}

ApiWorker::~ApiWorker() {
    {
        std::lock_guard lock(mutex_);
        stopping_ = true;
    }
    changed_.notify_one();
    worker_.join();
}

std::future<ApiReply> ApiWorker::submit(std::string method, std::string path, std::string body) {
    std::packaged_task<ApiReply(Store*)> request(
        [method = std::move(method), path = std::move(path), body = std::move(body)](Store* store) -> ApiReply {
            if (!store) return {500, {{"error", "保存処理を開始できませんでした。"}}};
            try {
                return handleApi(*store, method, path,
                                 method == "GET" || method == "DELETE" ? Json::object() : parseBody(body),
                                 openInShell);
            } catch (const AppError& error) {
                return {error.status, {{"error", error.what()}}};
            }
        });
    auto result = request.get_future();
    {
        std::lock_guard lock(mutex_);
        requests_.push_back(std::move(request));
    }
    changed_.notify_one();
    return result;
}

void ApiWorker::run(const fs::path& directory, const std::optional<fs::path>& explicitPath, bool demo,
                    const std::optional<fs::path>& legacyDirectory) {
    const auto initialized = CoInitializeEx(nullptr, COINIT_APARTMENTTHREADED | COINIT_DISABLE_OLE1DDE);
    std::optional<Store> store;
    try { store.emplace(directory, explicitPath, demo, legacyDirectory); } catch (const std::exception&) {}
    for (;;) {
        std::packaged_task<ApiReply(Store*)> request;
        {
            std::unique_lock lock(mutex_);
            changed_.wait(lock, [this] { return stopping_ || !requests_.empty(); });
            if (requests_.empty()) break;
            request = std::move(requests_.front());
            requests_.pop_front();
        }
        request(store ? &*store : nullptr);
    }
    if (SUCCEEDED(initialized)) CoUninitialize();
}
} // namespace ttm
