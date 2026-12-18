#pragma once

#include "api.hpp"

#include <condition_variable>
#include <deque>
#include <future>
#include <mutex>
#include <thread>

namespace ttm {
class ApiWorker {
public:
    ApiWorker(fs::path appDirectory, std::optional<fs::path> explicitPath, bool demo,
              std::optional<fs::path> legacyDirectory = std::nullopt);
    ~ApiWorker();
    ApiWorker(const ApiWorker&) = delete;
    ApiWorker& operator=(const ApiWorker&) = delete;

    std::future<ApiReply> submit(std::string method, std::string path, std::string body);

private:
    void run(const fs::path& directory, const std::optional<fs::path>& explicitPath, bool demo,
             const std::optional<fs::path>& legacyDirectory);
    std::mutex mutex_;
    std::condition_variable changed_;
    std::deque<std::packaged_task<ApiReply(Store*)>> requests_;
    bool stopping_ = false;
    std::thread worker_;
};
} // namespace ttm
