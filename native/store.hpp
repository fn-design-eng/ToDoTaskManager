#pragma once

#include <winsqlite/winsqlite3.h>
#include <nlohmann/json.hpp>

#include <chrono>
#include <filesystem>
#include <map>
#include <optional>
#include <stdexcept>
#include <string>
#include <string_view>

namespace ttm {
using Json = nlohmann::json;
namespace fs = std::filesystem;

inline constexpr std::string_view unassignedId = "__unassigned__";

class AppError : public std::runtime_error {
public:
    explicit AppError(std::string message, int status = 400)
        : std::runtime_error(message), status(status) {}
    const int status;
};

class DbError : public std::runtime_error {
public:
    DbError(sqlite3* db, int code);
    const int code;
};

class Db {
public:
    Db(const fs::path& path, int flags);
    ~Db();
    Db(const Db&) = delete;
    Db& operator=(const Db&) = delete;
    Db(Db&& other) noexcept;

    void exec(std::string_view sql);
    int execute(std::string_view sql, const Json& args = Json::array());
    Json rows(std::string_view sql, const Json& args = Json::array()) const;
    Json one(std::string_view sql, const Json& args = Json::array()) const;
    sqlite3* native() const { return handle_; }

private:
    sqlite3* handle_ = nullptr;
};

class Transaction {
public:
    explicit Transaction(Db& db, bool write = true);
    ~Transaction();
    Transaction(const Transaction&) = delete;
    Transaction& operator=(const Transaction&) = delete;
    void commit();

private:
    Db& db_;
    bool committed_ = false;
};

std::string utf8(std::wstring_view value);
std::wstring widen(std::string_view value);
std::string pathUtf8(const fs::path& path);
fs::path pathFromUtf8(std::string_view path);
std::string percentDecode(std::string_view value);

Json get(const Json& object, std::string_view key, Json defaultValue = nullptr);
std::string text(const Json& value, std::string_view field, std::size_t limit = 20000, bool required = false);
std::string id(const Json& value, std::string_view field = "ID");
std::string timestamp(const Json& value, std::string_view field);
std::string dueDate(const Json& value);
std::string color(const Json& value);
std::string nowIso();
std::string newId();
std::string systemTheme();
void writeJsonAtomically(const fs::path& path, const Json& value);
fs::path profileDirectory(std::optional<fs::path> legacyDirectory = std::nullopt);

class ProfileLock {
public:
    explicit ProfileLock(const fs::path& directory);
    ~ProfileLock();
    ProfileLock(const ProfileLock&) = delete;
    ProfileLock& operator=(const ProfileLock&) = delete;
private:
    void* handle_ = nullptr;
};
std::string normalizeLinkTarget(std::string target);
void validateLinkTarget(std::string_view kind, std::string_view target, bool checkExists);

void ensureTaskList(Db& db, std::string_view projectId);
Json project(Db& db, std::string_view projectId);
Json task(Db& db, std::string_view taskId);
Json projectOrder(Db& db);
Json collapsedProjects(const Json& value);
void saveProjectOrder(Db& db, const Json& order);

struct Undo {
    Json snapshot;
    std::chrono::steady_clock::time_point expires;
};

class Store {
public:
    Store(fs::path directory, std::optional<fs::path> explicitPath, bool demo,
          std::optional<fs::path> legacyDirectory = std::nullopt);

    Json state();
    Json quickChoices();
    std::string storagePath() const { return pathUtf8(path_); }
    Json exportData();
    Json importData(const Json& data);
    Json switchStorage(const Json& body);
    Json backup();

    Json createProject(const Json& body);
    Json updateProject(std::string_view projectId, const Json& body);
    Json moveProject(std::string_view projectId, const Json& body);
    Json createTask(const Json& body, bool requireActive = false);
    Json updateTask(std::string_view taskId, const Json& body);
    Json moveTask(std::string_view taskId, const Json& body);
    Json deleteTask(std::string_view taskId);
    Json restoreDeletedTask(const Json& body);
    Json updateUiSettings(const Json& body);

    Json createComment(const Json& body);
    Json createLink(const Json& body);
    void deleteLink(std::string_view linkId);
    Json link(std::string_view linkId);

private:
    Db connect() const;
    fs::path backupFile();
    void seedDemo();

    fs::path directory_;
    fs::path path_;
    bool demo_;
    bool profile_;
    std::optional<std::string> recovery_;
    std::map<std::string, Undo> undo_;
};
} // namespace ttm
