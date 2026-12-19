#include "store.hpp"

#include <algorithm>
#include <chrono>
#include <set>
#include <string>
#include <vector>

namespace ttm {

namespace {
Json args(std::initializer_list<Json> values) {
    Json result = Json::array();
    for (const auto& value : values) result.push_back(value);
    return result;
}

void onlyKeys(const Json& body, std::initializer_list<std::string_view> keys,
              const char* message, std::initializer_list<std::string_view> required = {}) {
    if (!body.is_object()) throw AppError(message);
    for (auto it = body.begin(); it != body.end(); ++it) {
        if (std::find(keys.begin(), keys.end(), it.key()) == keys.end()) throw AppError(message);
    }
    for (auto key : required) if (!body.contains(std::string(key))) throw AppError(message);
}

std::string statusValue(const Json& value) {
    if (!value.is_string()) throw AppError("ステータスが正しくありません。");
    auto s = value.get<std::string>();
    if (s != "todo" && s != "doing" && s != "waiting" && s != "done")
        throw AppError("ステータスが正しくありません。");
    return s;
}
std::string priorityValue(const Json& value) {
    if (!value.is_string()) throw AppError("優先度が正しくありません。");
    auto s = value.get<std::string>();
    if (s != "normal" && s != "high") throw AppError("優先度が正しくありません。");
    return s;
}
bool falseValue(const Json& value) {
    return value.is_null() || (value.is_boolean() && !value.get<bool>()) ||
           (value.is_number() && value.get<double>() == 0) ||
           (value.is_string() && value.get_ref<const std::string&>().empty()) ||
           ((value.is_array() || value.is_object()) && value.empty());
}
std::string statusLabel(const std::string& value) {
    if (value == "todo") return "未着手";
    if (value == "doing") return "進行中";
    if (value == "waiting") return "確認待ち";
    return "完了";
}
Json orderedTaskIds(Db& db, std::string_view projectId) {
    auto rows = db.rows("SELECT t.id FROM tasks t LEFT JOIN task_order o ON o.task_id=t.id "
                        "WHERE t.project_id=? ORDER BY COALESCE(o.sort_order,0),t.created_at DESC,t.id",
                        args({std::string(projectId)}));
    Json ids = Json::array();
    for (const auto& row : rows) ids.push_back(row.at("id"));
    return ids;
}
Json orderedTaskPositions(Db& db, std::string_view projectId) {
    return db.rows("SELECT t.id,COALESCE(o.sort_order,0) AS sort_order FROM tasks t "
                   "LEFT JOIN task_order o ON o.task_id=t.id WHERE t.project_id=? "
                   "ORDER BY COALESCE(o.sort_order,0),t.created_at DESC,t.id", args({std::string(projectId)}));
}
void writeTaskOrder(Db& db, const Json& ids) {
    for (size_t i = 0; i < ids.size(); ++i)
        db.execute("UPDATE task_order SET sort_order=? WHERE task_id=?", args({i, ids[i]}));
}
std::int64_t nextTaskOrder(Db& db, std::string_view projectId) {
    auto row = db.one("SELECT COALESCE(MAX(o.sort_order),-1)+1 AS n FROM tasks t "
                      "JOIN task_order o ON o.task_id=t.id WHERE t.project_id=?", args({std::string(projectId)}));
    const auto& position = row.at("n");
    if (!position.is_number_integer()) throw AppError("タスクの並び順を更新できません。", 409);
    return position.get<std::int64_t>();
}
void requireTaskList(Db& db, std::string_view projectId) {
    if (db.one("SELECT 1 FROM projects WHERE id=?", args({std::string(projectId)})).is_null())
        throw AppError("指定したリストが見つかりません。", 404);
}
}

void ensureTaskList(Db& db, std::string_view projectId) {
    if (projectId == unassignedId)
        db.execute("INSERT OR IGNORE INTO projects(id,name,description,color,archived,created_at) "
                   "VALUES(?,'未分類','','#808080',0,?)", args({std::string(unassignedId), nowIso()}));
}

Json project(Db& db, std::string_view projectId) {
    auto row = db.one("SELECT * FROM projects WHERE id=?", args({std::string(projectId)}));
    if (row.is_null()) throw AppError("リストが見つかりません。", 404);
    row["archived"] = row.at("archived").get<int>() != 0;
    return row;
}

Json task(Db& db, std::string_view taskId) {
    auto row = db.one("SELECT t.*,COALESCE(o.sort_order,0) AS sort_order FROM tasks t "
                      "LEFT JOIN task_order o ON o.task_id=t.id WHERE t.id=?", args({std::string(taskId)}));
    if (row.is_null()) throw AppError("タスクが見つかりません。", 404);
    return row;
}

Json collapsedProjects(const Json& value) {
    if (!value.is_array() || value.size() > 100000)
        throw AppError("「collapsed_projects」は分類IDの一覧で指定してください。");
    Json result = Json::array();
    std::set<std::string> seen;
    for (const auto& item : value) {
        auto key = id(item, "分類ID");
        if (seen.insert(key).second) result.push_back(key);
    }
    return result;
}

Json projectOrder(Db& db) {
    auto rows = db.rows("SELECT id FROM projects ORDER BY created_at,name");
    Json defaults = Json::array({std::string(unassignedId)});
    std::set<std::string> allowed{std::string(unassignedId)};
    for (const auto& row : rows) {
        auto key = row.at("id").get<std::string>();
        if (allowed.insert(key).second) defaults.push_back(key);
    }
    auto row = db.one("SELECT value FROM app_meta WHERE key='project_order'");
    if (row.is_null()) return defaults;
    auto saved = Json::parse(row.at("value").get<std::string>(), nullptr, false);
    if (!saved.is_array()) return defaults;
    for (const auto& item : saved) if (!item.is_string()) return defaults;
    Json result = Json::array();
    std::set<std::string> seen;
    for (const auto& item : saved) {
        auto key = item.get<std::string>();
        if (allowed.contains(key) && seen.insert(key).second) result.push_back(key);
    }
    for (const auto& item : defaults)
        if (seen.insert(item.get<std::string>()).second) result.push_back(item);
    return result;
}

void saveProjectOrder(Db& db, const Json& order) {
    db.execute("INSERT INTO app_meta(key,value) VALUES('project_order',?) "
               "ON CONFLICT(key) DO UPDATE SET value=excluded.value", args({order.dump()}));
}

Json Store::updateUiSettings(const Json& body) {
    onlyKeys(body, {"collapsed_projects"}, "画面設定の更新内容が正しくありません。", {"collapsed_projects"});
    auto collapsed = collapsedProjects(body.at("collapsed_projects"));
    auto db = connect();
    Transaction tx(db);
    std::set<std::string> allowed{std::string(unassignedId)};
    for (const auto& row : db.rows("SELECT id FROM projects")) allowed.insert(row.at("id").get<std::string>());
    Json filtered = Json::array();
    for (const auto& item : collapsed) if (allowed.contains(item.get<std::string>())) filtered.push_back(item);
    db.execute("INSERT INTO app_meta(key,value) VALUES('collapsed_projects',?) "
               "ON CONFLICT(key) DO UPDATE SET value=excluded.value", args({filtered.dump()}));
    tx.commit();
    return Json{{"collapsed_projects", filtered}};
}

Json Store::createProject(const Json& body) {
    auto name = text(get(body, "name"), "リスト名", 200, true);
    auto description = text(get(body, "description", ""), "説明", 10000);
    auto tint = color(get(body, "color", "#64748b"));
    auto key = newId();
    auto created = nowIso();
    auto db = connect();
    Transaction tx(db);
    auto order = projectOrder(db);
    db.execute("INSERT INTO projects(id,name,description,color,archived,created_at) VALUES(?,?,?,?,0,?)",
               args({key, name, description, tint, created}));
    order.push_back(key);
    saveProjectOrder(db, order);
    auto result = project(db, key);
    tx.commit();
    return result;
}

Json Store::updateProject(std::string_view projectId, const Json& body) {
    auto key = id(Json(std::string(projectId)), "リストID");
    if (key == unassignedId) throw AppError("「未分類」の名前変更・保管はできません。");
    onlyKeys(body, {"name", "description", "color", "archived"}, "リストの更新内容に未対応の項目があります。");
    auto db = connect();
    Transaction tx(db);
    auto old = project(db, key);
    auto name = text(get(body, "name", old.at("name")), "リスト名", 200, true);
    auto description = text(get(body, "description", old.at("description")), "説明", 10000);
    auto tint = color(get(body, "color", old.at("color")));
    auto archived = get(body, "archived", old.at("archived"));
    if (!archived.is_boolean()) throw AppError("「アーカイブ」は真偽値で指定してください。");
    db.execute("UPDATE projects SET name=?,description=?,color=?,archived=? WHERE id=?",
               args({name, description, tint, archived.get<bool>() ? 1 : 0, key}));
    auto result = project(db, key);
    tx.commit();
    return result;
}

Json Store::moveProject(std::string_view projectId, const Json& body) {
    auto key = id(Json(std::string(projectId)), "分類ID");
    onlyKeys(body, {"before_id"}, "分類の並べ替え内容が正しくありません。", {"before_id"});
    auto before = body.at("before_id");
    if (!before.is_null()) before = id(before, "移動先の分類ID");
    auto db = connect();
    Transaction tx(db);
    auto order = projectOrder(db);
    auto containsId = [&](const Json& value) { return std::find(order.begin(), order.end(), value) != order.end(); };
    if (!containsId(key)) throw AppError("リストが見つかりません。", 404);
    if (!before.is_null() && !containsId(before)) throw AppError("移動先のリストが見つかりません。", 404);
    if (key != unassignedId && project(db, key).at("archived").get<bool>())
        throw AppError("アーカイブ中の分類は並べ替えできません。");
    if (!before.is_null() && before != std::string(unassignedId) &&
        project(db, before.get<std::string>()).at("archived").get<bool>())
        throw AppError("アーカイブ中の分類を移動先には指定できません。");
    if (before != key) {
        Json reordered = Json::array();
        for (const auto& item : order) if (item != key) reordered.push_back(item);
        auto pos = before.is_null() ? reordered.end() : std::find(reordered.begin(), reordered.end(), before);
        reordered.insert(pos, key);
        if (reordered != order) saveProjectOrder(db, reordered);
        order = std::move(reordered);
    }
    tx.commit();
    return Json{{"project_order", order}};
}

Json Store::createTask(const Json& body, bool requireActive) {
    auto rawProject = get(body, "project_id", std::string(unassignedId));
    if (falseValue(rawProject)) rawProject = std::string(unassignedId);
    auto projectId = id(rawProject, "リストID");
    auto title = text(get(body, "title"), "タスク名", 300, true);
    auto description = text(get(body, "description", ""), "説明", 20000);
    auto status = statusValue(get(body, "status", "todo"));
    auto priority = priorityValue(get(body, "priority", "normal"));
    auto due = dueDate(get(body, "due_date", ""));
    auto key = newId();
    auto timestamp = nowIso();
    Json completed = status == "done" ? Json(timestamp) : Json(nullptr);
    auto db = connect();
    Transaction tx(db);
    ensureTaskList(db, projectId);
    requireTaskList(db, projectId);
    if (requireActive && project(db, projectId).at("archived").get<bool>())
        throw AppError("選択した分類は保管されています。分類を選び直してください。", 409);
    auto order = nextTaskOrder(db, projectId);
    db.execute("INSERT INTO tasks(id,project_id,title,description,status,priority,due_date,created_at,updated_at,completed_at) "
               "VALUES(?,?,?,?,?,?,?,?,?,?)", args({key, projectId, title, description, status, priority, due, timestamp, timestamp, completed}));
    db.execute("INSERT INTO task_order(task_id,sort_order) VALUES(?,?)", args({key, order}));
    db.execute("INSERT INTO events(id,task_id,kind,body,created_at) VALUES(?,?,'created',?,?)",
               args({newId(), key, "タスクを作成しました。", timestamp}));
    auto result = task(db, key);
    tx.commit();
    return result;
}

Json Store::updateTask(std::string_view taskId, const Json& body) {
    auto key = id(Json(std::string(taskId)), "タスクID");
    onlyKeys(body, {"project_id", "title", "description", "status", "priority", "due_date"},
             "タスクの更新内容に未対応の項目があります。");
    auto db = connect();
    Transaction tx(db);
    auto old = task(db, key);
    auto rawProject = get(body, "project_id", old.at("project_id"));
    if (falseValue(rawProject)) rawProject = std::string(unassignedId);
    auto projectId = id(rawProject, "リストID");
    ensureTaskList(db, projectId);
    requireTaskList(db, projectId);
    auto title = text(get(body, "title", old.at("title")), "タスク名", 300, true);
    auto description = text(get(body, "description", old.at("description")), "説明", 20000);
    auto status = statusValue(get(body, "status", old.at("status")));
    auto priority = priorityValue(get(body, "priority", old.at("priority")));
    auto due = dueDate(get(body, "due_date", old.at("due_date")));
    auto timestamp = nowIso();
    auto order = old.at("sort_order");
    bool moved = old.at("project_id") != projectId;
    if (moved) order = nextTaskOrder(db, projectId);
    auto completed = old.at("completed_at");
    if (old.at("status") != "done" && status == "done") completed = timestamp;
    else if (old.at("status") == "done" && status != "done") completed = nullptr;
    db.execute("UPDATE tasks SET project_id=?,title=?,description=?,status=?,priority=?,due_date=?,updated_at=?,completed_at=? WHERE id=?",
               args({projectId, title, description, status, priority, due, timestamp, completed, key}));
    if (moved) db.execute("UPDATE task_order SET sort_order=? WHERE task_id=?", args({order, key}));
    if (old.at("status") != status) {
        auto message = "ステータスを「" + statusLabel(old.at("status").get<std::string>()) +
                       "」から「" + statusLabel(status) + "」に変更しました。";
        db.execute("INSERT INTO events(id,task_id,kind,body,created_at) VALUES(?,?,'status',?,?)",
                   args({newId(), key, message, timestamp}));
    }
    auto result = task(db, key);
    tx.commit();
    return result;
}

Json Store::moveTask(std::string_view taskId, const Json& body) {
    auto key = id(Json(std::string(taskId)), "タスクID");
    onlyKeys(body, {"project_id", "before_id"}, "タスクの移動先が正しくありません。", {"project_id", "before_id"});
    auto projectId = id(body.at("project_id"), "リストID");
    auto before = body.at("before_id");
    if (!before.is_null()) before = id(before, "移動先タスクID");
    auto db = connect();
    Transaction tx(db);
    auto current = task(db, key);
    if (current.at("status") == "done") throw AppError("完了したタスクは移動できません。", 409);
    ensureTaskList(db, projectId);
    auto target = project(db, projectId);
    if (target.at("archived").get<bool>()) throw AppError("アーカイブ済みのリストには移動できません。", 409);
    if (before == key) throw AppError("移動先の位置が正しくありません。");
    if (!before.is_null()) {
        auto row = db.one("SELECT id,project_id,status FROM tasks WHERE id=?", args({before}));
        if (row.is_null()) throw AppError("移動先のタスクが見つかりません。", 404);
        if (row.at("project_id") != projectId || row.at("status") == "done")
            throw AppError("移動先の位置が正しくありません。");
    }
    auto sourceProjectId = current.at("project_id").get<std::string>();
    auto source = orderedTaskIds(db, sourceProjectId);
    auto original = source;
    auto destination = Json::array();
    for (const auto& item : source) if (item != key) destination.push_back(item);
    if (projectId != sourceProjectId) destination = orderedTaskIds(db, projectId);
    auto pos = before.is_null() ? destination.end() : std::find(destination.begin(), destination.end(), before);
    destination.insert(pos, key);
    if (projectId == sourceProjectId) {
        if (destination != original) writeTaskOrder(db, destination);
    } else {
        auto sourceProject = project(db, sourceProjectId);
        auto timestamp = nowIso();
        db.execute("UPDATE tasks SET project_id=?,updated_at=? WHERE id=?", args({projectId, timestamp, key}));
        Json remaining = Json::array();
        for (const auto& item : source) if (item != key) remaining.push_back(item);
        writeTaskOrder(db, remaining);
        writeTaskOrder(db, destination);
        auto message = "分類を「" + sourceProject.at("name").get<std::string>() +
                       "」から「" + target.at("name").get<std::string>() + "」へ移動しました。";
        db.execute("INSERT INTO events(id,task_id,kind,body,created_at) VALUES(?,?,'moved',?,?)",
                   args({newId(), key, message, timestamp}));
    }
    auto result = task(db, key);
    tx.commit();
    return result;
}

Json Store::deleteTask(std::string_view taskId) {
    auto key = id(Json(std::string(taskId)), "タスクID");
    auto db = connect();
    Transaction tx(db);
    auto current = task(db, key);
    if (db.one("SELECT sort_order FROM task_order WHERE task_id=?", args({key})).is_null())
        throw AppError("タスクの並び順を確認できません。", 409);
    auto sourceId = current.at("project_id").get<std::string>();
    auto source = db.one("SELECT archived FROM projects WHERE id=?", args({sourceId}));
    if (source.is_null()) throw AppError("タスクの分類が見つかりません。", 409);
    Json snapshot = {
        {"task", current},
        {"project_archived", source.at("archived").get<int>() != 0},
        {"project_order", orderedTaskPositions(db, sourceId)},
        {"comments", db.rows("SELECT * FROM comments WHERE task_id=? ORDER BY created_at,id", args({key}))},
        {"links", db.rows("SELECT * FROM links WHERE task_id=? ORDER BY created_at,id", args({key}))},
        {"events", db.rows("SELECT * FROM events WHERE task_id=? ORDER BY created_at,id", args({key}))},
        {"path", pathUtf8(path_)}
    };
    db.execute("DELETE FROM comments WHERE task_id=?", args({key}));
    db.execute("DELETE FROM links WHERE task_id=?", args({key}));
    db.execute("DELETE FROM events WHERE task_id=?", args({key}));
    db.execute("DELETE FROM task_order WHERE task_id=?", args({key}));
    db.execute("DELETE FROM tasks WHERE id=?", args({key}));
    tx.commit();
    auto now = std::chrono::steady_clock::now();
    for (auto it = undo_.begin(); it != undo_.end();) {
        if (it->second.expires <= now || it->second.snapshot.at("path") != snapshot.at("path")) it = undo_.erase(it);
        else ++it;
    }
    auto token = newId() + newId();
    undo_.emplace(token, Undo{std::move(snapshot), now + std::chrono::minutes(5)});
    while (undo_.size() > 32) {
        auto oldest = std::min_element(undo_.begin(), undo_.end(), [](const auto& a, const auto& b) {
            return a.second.expires < b.second.expires;
        });
        undo_.erase(oldest);
    }
    return Json{{"task_id", key}, {"title", current.at("title")}, {"undo_token", token}};
}

Json Store::restoreDeletedTask(const Json& body) {
    onlyKeys(body, {"undo_token"}, "削除取り消しの内容が正しくありません。", {"undo_token"});
    auto token = text(body.at("undo_token"), "取り消しトークン", 200, true);
    auto now = std::chrono::steady_clock::now();
    for (auto it = undo_.begin(); it != undo_.end();) {
        if (it->second.expires <= now || it->second.snapshot.at("path") != pathUtf8(path_)) it = undo_.erase(it);
        else ++it;
    }
    auto found = undo_.find(token);
    if (found == undo_.end()) throw AppError("削除取り消しの期限が過ぎたか、すでに使用されています。", 409);
    const auto& snapshot = found->second.snapshot;
    const auto& current = snapshot.at("task");
    auto key = current.at("id").get<std::string>();
    auto projectId = current.at("project_id").get<std::string>();
    auto db = connect();
    Json result;
    try {
        Transaction tx(db);
        if (!db.one("SELECT 1 FROM tasks WHERE id=?", args({key})).is_null())
            throw AppError("同じIDのタスクが存在するため、削除を取り消せません。", 409);
        auto source = db.one("SELECT archived FROM projects WHERE id=?", args({projectId}));
        if (source.is_null()) throw AppError("元の分類が見つからないため、削除を取り消せません。", 409);
        if ((source.at("archived").get<int>() != 0) != snapshot.at("project_archived").get<bool>())
            throw AppError("分類の保管状態が変わったため、削除を取り消せません。", 409);
        Json expected = Json::array();
        for (const auto& row : snapshot.at("project_order")) if (row.at("id") != key) expected.push_back(row);
        if (orderedTaskPositions(db, projectId) != expected)
            throw AppError("同じ分類のタスク順が変わったため、削除を取り消せません。", 409);
        for (const std::string table : {"comments", "links", "events"}) {
            for (const auto& row : snapshot.at(table)) {
                if (!db.one("SELECT 1 FROM " + table + " WHERE id=?", args({row.at("id")})).is_null())
                    throw AppError("関連データのIDが重複するため、削除を取り消せません。", 409);
            }
        }
        db.execute("INSERT INTO tasks(id,project_id,title,description,status,priority,due_date,created_at,updated_at,completed_at) "
                   "VALUES(?,?,?,?,?,?,?,?,?,?)",
                   args({current.at("id"), current.at("project_id"), current.at("title"), current.at("description"),
                         current.at("status"), current.at("priority"), current.at("due_date"), current.at("created_at"),
                         current.at("updated_at"), current.at("completed_at")}));
        db.execute("INSERT INTO task_order(task_id,sort_order) VALUES(?,?)", args({key, current.at("sort_order")}));
        for (const auto& row : snapshot.at("comments"))
            db.execute("INSERT INTO comments(id,task_id,body,created_at) VALUES(?,?,?,?)",
                       args({row.at("id"), row.at("task_id"), row.at("body"), row.at("created_at")}));
        for (const auto& row : snapshot.at("links"))
            db.execute("INSERT INTO links(id,project_id,task_id,label,target,kind,created_at) VALUES(?,?,?,?,?,?,?)",
                       args({row.at("id"), row.at("project_id"), row.at("task_id"), row.at("label"),
                             row.at("target"), row.at("kind"), row.at("created_at")}));
        for (const auto& row : snapshot.at("events"))
            db.execute("INSERT INTO events(id,task_id,kind,body,created_at) VALUES(?,?,?,?,?)",
                       args({row.at("id"), row.at("task_id"), row.at("kind"), row.at("body"), row.at("created_at")}));
        result = task(db, key);
        tx.commit();
    } catch (const DbError& error) {
        if ((error.code & 0xff) == SQLITE_CONSTRAINT)
            throw AppError("関連データが変更されたため、削除を取り消せません。", 409);
        throw;
    }
    undo_.erase(found);
    return result;
}

} // namespace ttm
