#include "api.hpp"

namespace ttm {
namespace {
bool singleSegment(std::string_view segment) {
    return !segment.empty() && segment.find('/') == segment.npos;
}

std::string decodeId(std::string_view segment, std::string_view label) {
    const auto value = percentDecode(segment);
    widen(value); // Reject invalid UTF-8 before SQLite or JSON serialization.
    return id(value, label);
}
} // namespace

Json parseBody(std::string_view raw) {
    if (raw.size() > maxBodyBytes) throw AppError("リクエストのサイズが上限を超えています。", 413);
    auto body = Json::parse(raw, nullptr, false);
    if (body.is_discarded()) throw AppError("JSONを読み取れませんでした。UTF-8形式を確認してください。");
    if (!body.is_object()) throw AppError("JSONの最上位はオブジェクトで指定してください。");
    return body;
}

ApiReply handleApi(Store& store, std::string_view method, std::string_view path,
                   const Json& body, const OpenLink& openLink) {
    try {
        path = path.substr(0, path.find_first_of("?#"));
        if (method == "GET") {
            if (path == "/api/quick-tasks") return {200, store.quickChoices()};
            if (path == "/api/state") return {200, store.state()};
            if (path == "/api/export") return {200, store.exportData()};
        } else {
            if (method != "DELETE" && !body.is_object())
                throw AppError("JSONの最上位はオブジェクトで指定してください。");
            if (method == "POST") {
                if (path == "/api/projects") return {201, store.createProject(body)};
                if (path == "/api/tasks") return {201, store.createTask(body)};
                if (path == "/api/quick-tasks") {
                    const auto expected = get(body, "expected_storage_path");
                    if (!expected.is_string() || expected.get<std::string>() != store.storagePath())
                        throw AppError("保存先が変更されました。分類を選び直してください。", 409);
                    if (!get(body, "project_id").is_string() || get(body, "project_id") == "")
                        throw AppError("分類を選択してください。");
                    return {201, store.createTask(body, true)};
                }
                if (path == "/api/tasks/restore-deleted") return {200, store.restoreDeletedTask(body)};
                if (path == "/api/ui-settings") return {200, {{"ui_settings", store.updateUiSettings(body)}}};
                if (path == "/api/comments") return {201, store.createComment(body)};
                if (path == "/api/links") return {201, store.createLink(body)};
                if (path == "/api/storage") return {200, store.switchStorage(body)};
                if (path == "/api/backup") return {200, store.backup()};
                if (path == "/api/import") return {200, store.importData(body)};
                if (path == "/api/open") {
                    const auto link = store.link(id(get(body, "id"), "リンクID"));
                    const auto kind = link.at("kind").get<std::string>();
                    const auto target = link.at("target").get<std::string>();
                    validateLinkTarget(kind, target, true);
                    if (!openLink || !openLink(target))
                        throw AppError("リンク先を既定のアプリで開けませんでした。", 500);
                    return {200, {{"ok", true}}};
                }
            }
            if (path.starts_with("/api/projects/")) {
                auto suffix = path.substr(std::string_view("/api/projects/").size());
                if (method == "POST" && suffix.ends_with("/move")) {
                    suffix.remove_suffix(5);
                    if (singleSegment(suffix)) return {200, store.moveProject(decodeId(suffix, "リストID"), body)};
                }
                if (method == "PATCH" && singleSegment(suffix))
                    return {200, store.updateProject(decodeId(suffix, "リストID"), body)};
            }
            if (path.starts_with("/api/tasks/")) {
                auto suffix = path.substr(std::string_view("/api/tasks/").size());
                if (method == "POST" && suffix.ends_with("/move")) {
                    suffix.remove_suffix(5);
                    if (singleSegment(suffix)) return {200, store.moveTask(decodeId(suffix, "タスクID"), body)};
                }
                if (singleSegment(suffix)) {
                    if (method == "PATCH") return {200, store.updateTask(decodeId(suffix, "タスクID"), body)};
                    if (method == "DELETE") return {200, store.deleteTask(decodeId(suffix, "タスクID"))};
                }
            }
            if (method == "DELETE" && path.starts_with("/api/links/")) {
                const auto suffix = path.substr(std::string_view("/api/links/").size());
                if (singleSegment(suffix)) {
                    store.deleteLink(decodeId(suffix, "リンクID"));
                    return {200, {{"ok", true}}};
                }
            }
        }
        throw AppError("APIが見つかりません。", 404);
    } catch (const AppError& error) {
        return {error.status, {{"error", error.what()}}};
    } catch (const DbError&) {
        return {500, {{"error", "データベース処理に失敗しました。"}}};
    } catch (const std::exception&) {
        return {500, {{"error", "サーバー内部でエラーが発生しました。"}}};
    }
}
} // namespace ttm
