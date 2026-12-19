#include "store.hpp"

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <ctime>
#include <fstream>
#include <iomanip>
#include <map>
#include <memory>
#include <set>
#include <sstream>
#include <unordered_map>
#include <vector>
#ifdef _WIN32
#include <windows.h>
#include <fcntl.h>
#include <io.h>
#endif

namespace ttm {
namespace {
bool createExclusive(const fs::path& path);
void copyDatabase(const fs::path& source, const fs::path& target);
constexpr char schema[] = R"SQL(
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS app_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
INSERT OR IGNORE INTO app_meta(key, value) VALUES ('format', 'todo-task-manager');
INSERT OR IGNORE INTO app_meta(key, value) VALUES ('schema_version', '1');
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
    color TEXT NOT NULL DEFAULT '#64748b', archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0, 1)),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK (status IN ('todo', 'doing', 'waiting', 'done')),
    priority TEXT NOT NULL CHECK (priority IN ('normal', 'high')), due_date TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL, completed_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_tasks_project ON tasks(project_id);
-- Keep task ordering in a side table so legacy positional INSERTs into tasks remain compatible.
CREATE TABLE IF NOT EXISTS task_order (
    task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE,
    sort_order INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS comments (
    id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    body TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_comments_task ON comments(task_id);
CREATE TABLE IF NOT EXISTS links (
    id TEXT PRIMARY KEY, project_id TEXT REFERENCES projects(id) ON DELETE CASCADE,
    task_id TEXT REFERENCES tasks(id) ON DELETE CASCADE, label TEXT NOT NULL, target TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('url', 'file', 'folder')), created_at TEXT NOT NULL,
    CHECK ((project_id IS NULL) <> (task_id IS NULL))
);
CREATE TABLE IF NOT EXISTS events (
    id TEXT PRIMARY KEY, task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    kind TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_task ON events(task_id);
PRAGMA user_version = 1;
)SQL";

void validateDb(const fs::path& path) {
    if (!fs::is_regular_file(path)) throw AppError("指定したデータベースファイルが見つかりません。");
    try {
        Db db(path, SQLITE_OPEN_READONLY);
        auto check = db.one("PRAGMA quick_check");
        if (check.empty() || check.begin().value() != "ok") throw AppError("データベースの整合性を確認できません。");
        auto meta = db.rows("SELECT key,value FROM app_meta");
        std::map<std::string,std::string> values;
        for (const auto& r : meta) values[r.at("key").get<std::string>()] = r.at("value").get<std::string>();
        if (values["format"] != "todo-task-manager" || values["schema_version"] != "1") throw AppError("このアプリのデータベースではありません。");
        const std::map<std::string,std::vector<std::string>> expected = {
            {"projects",{"id","name","description","color","archived","created_at"}},
            {"tasks",{"id","project_id","title","description","status","priority","due_date","created_at","updated_at","completed_at"}},
            {"comments",{"id","task_id","body","created_at"}}, {"links",{"id","project_id","task_id","label","target","kind","created_at"}},
            {"events",{"id","task_id","kind","body","created_at"}}
        };
        for (const auto& [table, cols] : expected) {
            std::set<std::string> actual;
            for (const auto& r : db.rows("PRAGMA table_info(" + table + ")")) actual.insert(r.at("name").get<std::string>());
            for (const auto& col : cols) if (!actual.contains(col)) throw AppError("データベースの形式が対応していません。");
        }
        auto ver = db.one("PRAGMA user_version");
        if (ver.empty() || ver.begin().value() != 1) throw AppError("データベースのバージョンが対応していません。");
    } catch (const AppError&) { throw; }
    catch (...) { throw AppError("選択したファイルを有効なデータベースとして読み取れません。"); }
}

void migrateOrder(const fs::path& path) {
    try {
        Db db(path, SQLITE_OPEN_READWRITE);
        db.exec("PRAGMA foreign_keys=ON");
        Transaction tx(db);
        db.exec("CREATE TABLE IF NOT EXISTS task_order (task_id TEXT PRIMARY KEY REFERENCES tasks(id) ON DELETE CASCADE, sort_order INTEGER NOT NULL)");
        std::map<std::string, long long> next;
        for (const auto& r : db.rows("SELECT t.project_id,MAX(o.sort_order) AS maximum FROM tasks t JOIN task_order o ON o.task_id=t.id GROUP BY t.project_id"))
            next[r.at("project_id").get<std::string>()] = r.at("maximum").get<long long>() + 1;
        for (const auto& r : db.rows("SELECT t.id,t.project_id FROM tasks t LEFT JOIN task_order o ON o.task_id=t.id WHERE o.task_id IS NULL ORDER BY CASE WHEN t.due_date='' THEN 1 ELSE 0 END,t.due_date,t.created_at DESC,t.id")) {
            auto pid = r.at("project_id").get<std::string>();
            db.execute("INSERT INTO task_order(task_id,sort_order) VALUES(?,?)", Json::array({r.at("id"),next[pid]++}));
        }
        tx.commit();
    } catch (...) { throw AppError("タスクの並び順を保存する準備ができません。保存先を確認してください。",409); }
}

void initializeDb(const fs::path& path) {
    fs::create_directories(path.parent_path());
    Db db(path, SQLITE_OPEN_READWRITE | SQLITE_OPEN_CREATE);
    Transaction tx(db);
    db.exec(schema);
    tx.commit();
}

Json readSettings(const fs::path& path) {
    std::ifstream in(path, std::ios::binary);
    if (!in) throw std::runtime_error("settings");
    return Json::parse(in);
}

void writeSettings(const fs::path& dir, const fs::path& path) {
    fs::create_directories(dir);
    auto settingsPath = dir / "settings.json";
    Json settings = Json::object();
    try { if (fs::exists(settingsPath)) { auto s = readSettings(settingsPath); if (s.is_object()) settings = std::move(s); } } catch (...) {}
    settings["storage_path"] = pathUtf8(path);
    settings.erase("theme");
    settings.erase("pending_portable_migration");
    try {
        writeJsonAtomically(settingsPath, settings);
    } catch (...) {
        throw AppError("保存先設定を書き込めません。アプリのフォルダーへのアクセス権を確認してください。",500);
    }
}
}

void writeJsonAtomically(const fs::path& path, const Json& value) {
    fs::create_directories(path.parent_path());
    auto temp = path.parent_path() / ("." + path.filename().string() + "." + newId() + ".tmp");
    try {
        { std::ofstream out(temp, std::ios::binary | std::ios::trunc); out.exceptions(std::ios::badbit | std::ios::failbit); out << value.dump(2) << '\n'; out.flush(); }
#ifdef _WIN32
        HANDLE file = CreateFileW(temp.c_str(), GENERIC_WRITE, FILE_SHARE_READ, nullptr, OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
        if (file == INVALID_HANDLE_VALUE) throw std::runtime_error("open settings");
        bool flushed = FlushFileBuffers(file) != 0;
        CloseHandle(file);
        if (!flushed) throw std::runtime_error("flush settings");
        if (!MoveFileExW(temp.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH)) throw std::runtime_error("replace settings");
#else
        fs::rename(temp,path);
#endif
    } catch (...) { std::error_code ec; fs::remove(temp,ec); throw; }
}

Store::Store(fs::path directory, std::optional<fs::path> explicitPath, bool demo,
             std::optional<fs::path> legacyDirectory)
    : directory_(fs::absolute(directory).lexically_normal()), demo_(demo),
      profile_(legacyDirectory.has_value() && !demo && !explicitPath) {
    const auto defaultPath = directory_ / "data" / "tasks.sqlite3";
    path_ = demo_ ? directory_ / "data" / "demo.sqlite3" : explicitPath ? fs::absolute(*explicitPath).lexically_normal() : defaultPath;
    bool savedPath = false;
    try {
        std::unique_ptr<ProfileLock> profileLock;
        if (legacyDirectory && !demo_ && !explicitPath) {
            profileLock = std::make_unique<ProfileLock>(directory_);
            if (!fs::exists(directory_ / L"settings.json") && !fs::exists(defaultPath)) {
                const auto legacy = fs::absolute(*legacyDirectory).lexically_normal();
                const auto oldDefault = legacy / L"data" / L"tasks.sqlite3";
                const auto oldSettings = legacy / L"settings.json";
                if (fs::exists(oldSettings) || fs::exists(oldDefault)) {
                    Json settings = Json::object();
                    if (fs::exists(oldSettings)) {
                        try { settings = readSettings(oldSettings); }
                        catch (...) { settings = Json::object(); }
                        if (!settings.is_object() || !settings.contains("storage_path") ||
                            !settings["storage_path"].is_string() || settings["storage_path"].get<std::string>().empty()) {
                            writeJsonAtomically(directory_ / L"settings.json", Json::object());
                            recovery_ = "保存先設定を読み取れません。設定画面からデータベースを選択してください。";
                            return;
                        }
                    }
                    auto source = fs::exists(oldSettings)
                        ? fs::absolute(pathFromUtf8(settings["storage_path"].get<std::string>())).lexically_normal()
                        : oldDefault;
                    const auto sourceName = source.native();
                    const auto defaultName = oldDefault.native();
                    const bool portableDefault = CompareStringOrdinal(sourceName.c_str(), -1, defaultName.c_str(), -1, TRUE) == CSTR_EQUAL;
                    // Remember the source before attempting migration so a failed copy can be recovered.
                    settings["storage_path"] = pathUtf8(source);
                    if (portableDefault) settings["pending_portable_migration"] = true;
                    writeJsonAtomically(directory_ / L"settings.json", settings);
                }
            }
        }
        if (!demo_ && !explicitPath) {
            auto settingsPath = directory_ / "settings.json";
            if (fs::exists(settingsPath)) {
                try {
                    auto settings = readSettings(settingsPath);
                    if (!settings.is_object() || !settings.contains("storage_path") ||
                        !settings["storage_path"].is_string() || settings["storage_path"].get<std::string>().empty()) {
                        recovery_ = "保存先設定を読み取れません。設定画面からデータベースを選択してください。";
                        return;
                    }
                    path_ = fs::absolute(pathFromUtf8(settings["storage_path"].get<std::string>())).lexically_normal();
                    savedPath = true;
                    if (profile_ && settings.contains("pending_portable_migration") &&
                        settings["pending_portable_migration"] == true) {
                        validateDb(path_);
                        // A previous attempt may have published a snapshot before updating settings.
                        // Never adopt that file without knowing its origin.
                        const auto target = fs::exists(defaultPath)
                            ? directory_ / L"data" / (L"tasks_" + widen(newId()) + L".sqlite3")
                            : defaultPath;
                        copyDatabase(path_, target);
                        settings["storage_path"] = pathUtf8(target);
                        settings.erase("pending_portable_migration");
                        writeJsonAtomically(settingsPath, settings);
                        path_ = target;
                    }
                } catch (const AppError& error) {
                    recovery_ = std::string("保存先を移行できませんでした。元のファイルは保持されています。 ") +
                        error.what() + " 設定画面からデータベースを選択してください。";
                    return;
                } catch (...) {
                    recovery_ = "保存先設定ファイルを読み取れません。設定画面からデータベースを選択してください。";
                    return;
                }
            }
        }
        if (!savedPath && !fs::exists(path_)) initializeDb(path_);
        validateDb(path_);
        migrateOrder(path_);
        if (!demo_ && !explicitPath && !savedPath) writeSettings(directory_, path_);
        if (demo_) {
            auto db = connect();
            if (db.one("SELECT id FROM projects LIMIT 1").is_null()) seedDemo();
        }
    } catch (const std::exception& e) {
        std::string message = dynamic_cast<const AppError*>(&e) ? e.what() : "起動時にデータベースを開けません。";
        recovery_ = savedPath ? "保存先を開けません: " + message + " 設定画面からデータベースを開くか、新規作成してください。"
                              : message + " 設定画面から保存先を開くか、新しいデータベースを作成してください。";
    }
}

Json Store::quickChoices() {
    Json projects = Json::array(), order = Json::array();
    if (!recovery_) {
        auto db = connect();
        Transaction tx(db, false);
        projects = db.rows("SELECT id,name,archived FROM projects ORDER BY created_at,name");
        for (auto& p : projects) p["archived"] = p.at("archived").get<int>() != 0;
        order = projectOrder(db);
        tx.commit();
    }
    return {{"projects",projects},{"ui_settings",{{"project_order",order}}},
            {"storage",{{"path",pathUtf8(path_)},{"recovery",recovery_.has_value()}}}};
}

Json Store::state() {
    Json projects = Json::array(), tasks = Json::array(), comments = Json::array(), links = Json::array(), events = Json::array();
    Json ui = {{"collapsed_projects",Json::array()},{"project_order",Json::array({"__unassigned__"})}};
    if (!recovery_) {
        auto db = connect();
        Transaction tx(db, false);
        projects = db.rows("SELECT * FROM projects ORDER BY created_at,name");
        std::set<std::string> allowed{"__unassigned__"};
        for (auto& p : projects) {
            allowed.insert(p.at("id").get<std::string>());
            p["archived"] = p.at("archived").get<int>() != 0;
        }
        tasks = db.rows("SELECT t.*,COALESCE(o.sort_order,0) AS sort_order FROM tasks t LEFT JOIN task_order o ON o.task_id=t.id ORDER BY CASE WHEN t.due_date='' THEN 1 ELSE 0 END,t.due_date,t.created_at DESC,t.id");
        comments = db.rows("SELECT * FROM comments ORDER BY created_at DESC");
        links = db.rows("SELECT * FROM links ORDER BY created_at DESC");
        events = db.rows("SELECT * FROM events ORDER BY created_at DESC");
        auto row = db.one("SELECT value FROM app_meta WHERE key='collapsed_projects'");
        if (!row.is_null()) {
            try {
                auto collapsed = Json::parse(row.at("value").get<std::string>());
                if (collapsed.is_array() && std::all_of(collapsed.begin(),collapsed.end(),[](const Json& v){ return v.is_string(); }))
                    for (const auto& p : collapsed) if (allowed.contains(p.get<std::string>())) ui["collapsed_projects"].push_back(p);
            } catch (...) {}
        }
        ui["project_order"] = projectOrder(db);
        tx.commit();
    }
    return {{"projects",projects},{"tasks",tasks},{"comments",comments},{"links",links},{"events",events},
            {"ui_settings",ui},{"demo",demo_},{"storage",{{"path",pathUtf8(path_)},{"recovery",recovery_.has_value()},{"can_copy_to_profile",profile_}}},
            {"startup_error",recovery_ ? Json(*recovery_) : Json(nullptr)},{"theme",systemTheme()}};
}

Json Store::exportData() {
    auto s = state();
    if (recovery_) throw AppError("保存先データベースを開いてからエクスポートしてください。",409);
    Json result = {{"format","todo-task-manager"},{"version",1}};
    for (const char* key : {"projects","tasks","comments","links","events","demo","ui_settings"}) result[key] = s.at(key);
    return result;
}

fs::path Store::backupFile() {
    if (recovery_) throw AppError("保存先データベースを開いてからバックアップしてください。",409);
    fs::path target;
    bool owned = false;
    try {
        auto dir = path_.parent_path() / "backups";
        fs::create_directories(dir);
        auto stamp = nowIso();
        stamp.erase(std::remove_if(stamp.begin(),stamp.end(),[](char c){return c=='-' || c==':' || c=='Z';}),stamp.end());
        std::replace(stamp.begin(),stamp.end(),'T','_');
        auto uid = newId();
        target = dir / pathFromUtf8(pathUtf8(path_.stem()) + "_" + stamp + "_" + uid.substr(0,8) + ".sqlite3");
        Db source(path_, SQLITE_OPEN_READONLY);
        if (!createExclusive(target)) throw std::runtime_error("backup create");
        owned = true;
        {
            Db dest(target, SQLITE_OPEN_READWRITE);
            auto* b = sqlite3_backup_init(dest.native(),"main",source.native(),"main");
            if (!b) throw std::runtime_error("backup init");
            int rc = sqlite3_backup_step(b,-1);
            int finish = sqlite3_backup_finish(b);
            if (rc != SQLITE_DONE || finish != SQLITE_OK) throw std::runtime_error("backup step");
        }
        return target;
    } catch (...) {
        std::error_code ec;
        if (owned) fs::remove(target,ec);
        throw AppError("バックアップを作成できませんでした。インポートを中止しました。",500);
    }
}

Json Store::backup() { return {{"filename",pathUtf8(backupFile())}}; }

namespace {
bool createExclusive(const fs::path& path) {
#ifdef _WIN32
    HANDLE h = CreateFileW(path.c_str(), GENERIC_WRITE, 0, nullptr, CREATE_NEW, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (h == INVALID_HANDLE_VALUE) return false;
    CloseHandle(h);
    return true;
#else
    if (auto* file = std::fopen(path.string().c_str(),"wx")) { std::fclose(file); return true; }
    return false;
#endif
}

void copyDatabase(const fs::path& sourcePath, const fs::path& target) {
    fs::create_directories(target.parent_path());
    const auto temporary = target.parent_path() / (L".migration-" + widen(newId()) + L".tmp");
    if (!createExclusive(temporary)) throw AppError("移行用ファイルを作成できません。", 500);
    try {
        {
            Db source(sourcePath, SQLITE_OPEN_READONLY);
            Db destination(temporary, SQLITE_OPEN_READWRITE);
            auto* backup = sqlite3_backup_init(destination.native(), "main", source.native(), "main");
            if (!backup) throw std::runtime_error("backup init");
            int result = SQLITE_OK;
            int retries = 0;
            do {
                result = sqlite3_backup_step(backup, 256);
                if (result == SQLITE_BUSY || result == SQLITE_LOCKED) {
                    if (++retries >= 100) break;
                    Sleep(50);
                }
            } while (result == SQLITE_OK || result == SQLITE_BUSY || result == SQLITE_LOCKED);
            const int finished = sqlite3_backup_finish(backup);
            if (result != SQLITE_DONE || finished != SQLITE_OK) throw std::runtime_error("backup step");
        }
        validateDb(temporary);
        HANDLE file = CreateFileW(temporary.c_str(), GENERIC_WRITE, FILE_SHARE_READ, nullptr,
                                  OPEN_EXISTING, FILE_ATTRIBUTE_NORMAL, nullptr);
        if (file == INVALID_HANDLE_VALUE) throw std::runtime_error("open migration");
        const bool flushed = FlushFileBuffers(file) != 0;
        CloseHandle(file);
        if (!flushed || !MoveFileExW(temporary.c_str(), target.c_str(), MOVEFILE_WRITE_THROUGH))
            throw std::runtime_error("publish migration");
    } catch (...) {
        std::error_code error;
        fs::remove(temporary, error);
        throw AppError("データベースをアプリ用フォルダーへコピーできませんでした。元のファイルは保持されています。", 500);
    }
}
}

Json Store::switchStorage(const Json& body) {
    if (demo_) throw AppError("デモ用データベースの保存先は変更できません。",409);
    auto action = get(body,"action");
    if (!action.is_string() || (action != "open" && action != "create" && action != "copy-to-profile"))
        throw AppError("保存先の操作を確認してください。");
    if (action == "copy-to-profile" && !profile_) throw AppError("この起動方法ではデータを移行できません。", 409);
    auto raw = text(get(body,"path"),"保存先",4000,true);
    auto candidate = pathFromUtf8(raw);
    if (!candidate.is_absolute()) throw AppError("保存先には絶対パスを指定してください。");
    candidate = fs::absolute(candidate).lexically_normal();
    bool created = false;
    std::unique_ptr<ProfileLock> profileLock;
    if (profile_) profileLock = std::make_unique<ProfileLock>(directory_);
    try {
        if (action == "copy-to-profile") {
            validateDb(candidate);
            const auto target = directory_ / L"data" / (L"tasks_" + widen(newId()) + L".sqlite3");
            copyDatabase(candidate, target);
            candidate = target;
            created = true;
            migrateOrder(candidate);
        } else if (action == "open") {
            validateDb(candidate);
            migrateOrder(candidate);
        } else {
            if (fs::exists(candidate)) throw AppError("同じ名前のファイルがすでにあります。既存ファイルは上書きしません。別の名前を指定してください。",409);
            if (!fs::is_directory(candidate.parent_path())) throw AppError("保存先のフォルダーが見つかりません。");
            if (!createExclusive(candidate)) throw AppError("同じ名前のファイルがすでにあります。既存ファイルは上書きしません。別の名前を指定してください。",409);
            created = true;
            initializeDb(candidate);
            validateDb(candidate);
        }
        writeSettings(directory_,candidate);
    } catch (...) {
        if (created) { std::error_code ec; fs::remove(candidate,ec); }
        throw;
    }
    path_ = candidate;
    recovery_.reset();
    undo_.clear();
    return state();
}

namespace {
Json validateImport(const Json& value) {
    if (!value.is_object() || get(value,"format") != "todo-task-manager" || get(value,"version") != 1)
        throw AppError("このJSONの形式またはバージョンに対応していません。");
    const std::vector<std::string> fields = {"projects","tasks","comments","links","events"};
    for (const auto& field : fields) {
        auto v = get(value,field);
        if (!v.is_array() || v.size() > 100000) throw AppError("JSONの" + field + "項目が正しくありません。");
    }
    if (value.contains("demo") && !value.at("demo").is_boolean()) throw AppError("JSONのdemo項目が正しくありません。");
    Json result = Json::object();
    std::map<std::string,std::set<std::string>> seen;
    auto identify = [&](const std::string& group, const Json& row) {
        if (!row.is_object()) throw AppError("JSON内のデータ形式が正しくありません。");
        auto key = id(get(row,"id"));
        if (!seen[group].insert(key).second) throw AppError("JSONに重複したIDがあります。");
        return key;
    };
    for (const auto& field : fields) result[field] = Json::array();
    for (const auto& r : value.at("projects")) {
        auto key = identify("projects",r);
        auto archived = get(r,"archived");
        if (!archived.is_boolean()) throw AppError("JSONのアーカイブ項目が正しくありません。");
        result["projects"].push_back({{"id",key},{"name",text(get(r,"name"),"リスト名",200,true)},
            {"description",text(get(r,"description",""),"説明",10000)},{"color",color(get(r,"color","#64748b"))},
            {"archived",archived},{"created_at",timestamp(get(r,"created_at"),"作成日時")}});
    }
    std::map<std::string,long long> fallback;
    std::map<std::string,std::vector<std::pair<std::uint64_t,std::size_t>>> order;
    for (const auto& r : value.at("tasks")) {
        auto key = identify("tasks",r);
        auto pid = id(get(r,"project_id"),"リストID");
        if (!seen["projects"].contains(pid)) throw AppError("JSONのタスクが存在しないリストを参照しています。");
        auto status = get(r,"status"), priority = get(r,"priority");
        if ((status != "todo" && status != "doing" && status != "waiting" && status != "done") ||
            (priority != "normal" && priority != "high")) throw AppError("JSONのタスクのステータスまたは優先度が正しくありません。");
        auto completed = get(r,"completed_at");
        if (!completed.is_null()) completed = timestamp(completed,"完了日時");
        auto so = get(r,"sort_order",fallback[pid]++);
        if (!so.is_number_integer() || (!so.is_number_unsigned() && so.get<std::int64_t>() < 0))
            throw AppError("JSONのタスクのsort_orderが正しくありません。");
        order[pid].emplace_back(so.get<std::uint64_t>(),result["tasks"].size());
        result["tasks"].push_back({{"id",key},{"project_id",pid},{"title",text(get(r,"title"),"タスク名",300,true)},
            {"description",text(get(r,"description",""),"説明",20000)},{"status",status},{"priority",priority},
            {"due_date",dueDate(get(r,"due_date",""))},{"created_at",timestamp(get(r,"created_at"),"作成日時")},
            {"updated_at",timestamp(get(r,"updated_at"),"更新日時")},{"completed_at",completed},{"sort_order",so}});
    }
    for (auto& [pid,items] : order) {
        std::stable_sort(items.begin(),items.end(),[](const auto& a,const auto& b){ return a.first < b.first; });
        for (std::size_t i=0;i<items.size();++i) result["tasks"][items[i].second]["sort_order"] = i;
    }
    for (const auto& r : value.at("comments")) {
        auto key = identify("comments",r);
        auto tid = id(get(r,"task_id"),"タスクID");
        if (!seen["tasks"].contains(tid)) throw AppError("JSONのコメントが存在しないタスクを参照しています。");
        result["comments"].push_back({{"id",key},{"task_id",tid},{"body",text(get(r,"body"),"コメント",10000,true)},
                                      {"created_at",timestamp(get(r,"created_at"),"作成日時")}});
    }
    for (const auto& r : value.at("links")) {
        auto key = identify("links",r);
        auto pid = get(r,"project_id"), tid = get(r,"task_id");
        if (!pid.is_null()) pid = id(pid,"リストID");
        if (!tid.is_null()) tid = id(tid,"タスクID");
        if (pid.is_null() == tid.is_null()) throw AppError("JSONのリンクはリストまたはタスクのどちらか一方に関連付けてください。");
        if (!tid.is_null() && !seen["tasks"].contains(tid.get<std::string>())) throw AppError("JSONのリンクが存在しないタスクを参照しています。");
        if (!pid.is_null() && !seen["projects"].contains(pid.get<std::string>())) throw AppError("JSONのリンクが存在しないリストを参照しています。");
        auto kind = get(r,"kind");
        if (kind != "url" && kind != "file" && kind != "folder") throw AppError("JSONのリンク種別が正しくありません。");
        auto target = text(get(r,"target"),"リンク先",4000,true);
        validateLinkTarget(kind.get<std::string>(),target,false);
        result["links"].push_back({{"id",key},{"project_id",pid},{"task_id",tid},{"label",text(get(r,"label"),"リンク名",200,true)},
            {"target",target},{"kind",kind},{"created_at",timestamp(get(r,"created_at"),"作成日時")}});
    }
    for (const auto& r : value.at("events")) {
        auto key = identify("events",r);
        auto tid = id(get(r,"task_id"),"タスクID");
        if (!seen["tasks"].contains(tid)) throw AppError("JSONの履歴が存在しないタスクを参照しています。");
        result["events"].push_back({{"id",key},{"task_id",tid},{"kind",text(get(r,"kind"),"イベント種別",100,true)},
            {"body",text(get(r,"body"),"イベント内容",10000,true)},{"created_at",timestamp(get(r,"created_at"),"作成日時")}});
    }
    auto ui = get(value,"ui_settings",Json::object());
    if (!ui.is_object()) throw AppError("JSONの画面設定が正しくありません。");
    for (auto it=ui.begin();it!=ui.end();++it)
        if (it.key() != "collapsed_projects" && it.key() != "project_order") throw AppError("JSONの画面設定が正しくありません。");
    auto collapsed = collapsedProjects(get(ui,"collapsed_projects",Json::array()));
    auto known = seen["projects"];
    known.insert("__unassigned__");
    for (const auto& p : collapsed) if (!known.contains(p.get<std::string>())) throw AppError("JSONの画面設定が存在しないリストを参照しています。");
    Json projectOrderValue = Json::array();
    std::set<std::string> ordered;
    if (ui.contains("project_order")) {
        auto raw = ui.at("project_order");
        if (!raw.is_array() || raw.size() > 100000) throw AppError("JSONのproject_orderは分類IDの一覧で指定してください。");
        for (const auto& p : raw) {
            auto key = id(p,"分類ID");
            if (!known.contains(key)) throw AppError("JSONの並び順が存在しない分類を参照しています。");
            if (!ordered.insert(key).second) throw AppError("JSONの並び順に重複した分類があります。");
            projectOrderValue.push_back(key);
        }
    }
    if (ordered.insert("__unassigned__").second) projectOrderValue.push_back("__unassigned__");
    for (const auto& p : result["projects"]) {
        auto key = p.at("id").get<std::string>();
        if (ordered.insert(key).second) projectOrderValue.push_back(key);
    }
    result["ui_settings"] = {{"collapsed_projects",collapsed},{"project_order",projectOrderValue}};
    return result;
}
}

Json Store::importData(const Json& data) {
    auto rows = validateImport(data);
    if (recovery_) throw AppError("保存先データベースを開いてからインポートしてください。",409);
    auto db = connect();
    Transaction tx(db);
    backupFile();
    for (const char* table : {"comments","links","events","tasks","projects"}) db.exec(std::string("DELETE FROM ") + table);
    auto insert = [&](const char* table, const std::vector<std::string>& keys) {
        std::string sql = std::string("INSERT INTO ") + table + "(";
        std::string placeholders;
        for (std::size_t i=0;i<keys.size();++i) {
            if (i) { sql += ","; placeholders += ","; }
            sql += keys[i]; placeholders += "?";
        }
        sql += ") VALUES(" + placeholders + ")";
        for (const auto& row : rows.at(table)) {
            Json args = Json::array();
            for (const auto& key : keys) args.push_back(key == "archived" ? Json(row.at(key).get<bool>() ? 1 : 0) : row.at(key));
            db.execute(sql,args);
        }
    };
    insert("projects",{"id","name","description","color","archived","created_at"});
    insert("tasks",{"id","project_id","title","description","status","priority","due_date","created_at","updated_at","completed_at"});
    for (const auto& row : rows.at("tasks"))
        db.execute("INSERT INTO task_order(task_id,sort_order) VALUES(?,?)",Json::array({row.at("id"),row.at("sort_order")}));
    insert("comments",{"id","task_id","body","created_at"});
    insert("links",{"id","project_id","task_id","label","target","kind","created_at"});
    insert("events",{"id","task_id","kind","body","created_at"});
    db.execute("INSERT INTO app_meta(key,value) VALUES('collapsed_projects',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
               Json::array({rows.at("ui_settings").at("collapsed_projects").dump()}));
    saveProjectOrder(db,rows.at("ui_settings").at("project_order"));
    tx.commit();
    undo_.clear();
    return state();
}

namespace {
std::tm calendarTime(std::time_t value, bool utc) {
    std::tm result{};
#ifdef _WIN32
    if (utc) gmtime_s(&result,&value); else localtime_s(&result,&value);
#else
    if (utc) gmtime_r(&value,&result); else localtime_r(&value,&result);
#endif
    return result;
}
std::string formatTime(std::tm tm, const char* format) {
    std::ostringstream out;
    out << std::put_time(&tm,format);
    return out.str();
}
}

void Store::seedDemo() {
    struct SampleProject { const char* name; const char* description; const char* color; };
    const SampleProject projects[] = {
        {"A社 設備更新","受変電設備の更新計画と現地調査を管理します。","#2563eb"},
        {"B社 図面改訂","配管系統図と機器配置図の改訂。","#0f766e"},
        {"社内・その他","社内作業、定例、共有タスクをまとめます。","#7c3aed"}
    };
    const char* titles[] = {"現地調査の日程を確定する","既設盤の写真を整理する","見積条件を協力会社へ送る",
        "配管ルートの変更点を確認する","改訂図面のチェックを依頼する","機器表を更新する",
        "月次の進捗をまとめる","議事録を共有する","来週の作業予定を確認する"};
    const char* statuses[] = {"doing","todo","waiting","done","todo","doing","done","waiting","todo"};
    auto db = connect();
    Transaction tx(db);
    std::vector<std::string> pids;
    for (const auto& p : projects) {
        auto pid = newId();
        pids.push_back(pid);
        db.execute("INSERT INTO projects(id,name,description,color,archived,created_at) VALUES(?,?,?,?,0,?)",
            Json::array({pid,p.name,p.description,p.color,nowIso()}));
    }
    std::string lastTask;
    const auto current = std::time(nullptr);
    for (int i=0;i<9;++i) {
        auto tid = newId();
        lastTask = tid;
        auto created = formatTime(calendarTime(current - (i%6)*86400,true),"%Y-%m-%dT%H:%M:%SZ");
        std::string due;
        if (i != 2 && i != 7) {
            auto date = calendarTime(current,false);
            date.tm_mday += i-3;
            date.tm_hour = 12;
            date.tm_isdst = -1;
            auto adjusted = std::mktime(&date);
            due = formatTime(calendarTime(adjusted,false),"%Y-%m-%d");
        }
        int group = i<3 ? 0 : i<6 ? 1 : 2;
        bool high = i==0 || i==3 || i==6;
        db.execute("INSERT INTO tasks(id,project_id,title,description,status,priority,due_date,created_at,updated_at,completed_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            Json::array({tid,pids[group],titles[i],std::string(titles[i])+"。関係者へ共有し、完了後に記録を残します。",
                statuses[i],high?"high":"normal",due,created,created,std::string(statuses[i])=="done" ? Json(created) : Json(nullptr)}));
        db.execute("INSERT INTO task_order(task_id,sort_order) VALUES(?,?)",Json::array({tid,i%3}));
        db.execute("INSERT INTO events(id,task_id,kind,body,created_at) VALUES(?,?,?,?,?)",
            Json::array({newId(),tid,"created","タスクを作成しました。",created}));
        if (i==0 || i==4 || i==6)
            db.execute("INSERT INTO comments(id,task_id,body,created_at) VALUES(?,?,?,?)",
                Json::array({newId(),tid,"担当者と期限を確認しました。次回の打ち合わせで状況を共有します。",created}));
    }
    db.execute("INSERT INTO links(id,project_id,task_id,label,target,kind,created_at) VALUES(?,?,NULL,?,?,'url',?)",
        Json::array({newId(),pids[0],"設備更新の参考資料","https://www.meti.go.jp/",nowIso()}));
    db.execute("INSERT INTO links(id,project_id,task_id,label,target,kind,created_at) VALUES(?,NULL,?,?,?,'folder',?)",
        Json::array({newId(),lastTask,"共有フォルダー",pathUtf8(directory_),nowIso()}));
    tx.commit();
}
} // namespace ttm
