#include "store.hpp"

#include <windows.h>
#include <urlmon.h>
#include <shlwapi.h>
#include <wrl/client.h>

#include <algorithm>
#include <array>

namespace ttm {
namespace {
std::string lowerAscii(std::string_view input) {
    std::string result(input);
    for (auto& c : result) if (c >= 'A' && c <= 'Z') c = static_cast<char>(c + 'a' - 'A');
    return result;
}

bool isWebUrl(std::string_view target) {
    const auto colon = target.find(':');
    const auto scheme = lowerAscii(target.substr(0, colon));
    return scheme == "http" || scheme == "https";
}

void checkWebUrl(std::string_view target) {
    constexpr auto message = "URLはユーザー情報のないHTTPまたはHTTPSアドレスで指定してください。";
    if (!isWebUrl(target) || target.find_first_of("\\\r\n\t") != target.npos || target.find('\0') != target.npos)
        throw AppError(message);
    const auto separator = target.find("://");
    if (separator == target.npos) throw AppError(message);
    const auto path = target.substr(separator + 3);
    const auto authority = path.substr(0, path.find_first_of("/?#"));
    if (authority.empty() || authority.find('@') != authority.npos) throw AppError(message);

    // Interpret the address through the same Windows URL API used by the shell.
    Microsoft::WRL::ComPtr<IUri> uri;
    const auto wide = widen(target);
    if (FAILED(CreateUri(wide.c_str(), Uri_CREATE_NO_DECODE_EXTRA_INFO, 0, &uri))) throw AppError(message);
    DWORD scheme = 0;
    if (FAILED(uri->GetScheme(&scheme)) || (scheme != URL_SCHEME_HTTP && scheme != URL_SCHEME_HTTPS))
        throw AppError(message);
    BSTR host = nullptr;
    const auto result = uri->GetHost(&host);
    const bool hasHost = SUCCEEDED(result) && host && SysStringLen(host) > 0;
    SysFreeString(host);
    if (!hasHost) throw AppError(message);
}

std::string trimLink(std::string value) {
    if (value.empty()) return {};
    try {
        return text(value, "リンク先", value.size(), true);
    } catch (const AppError&) {
        // A value composed only of whitespace is allowed after removing wrappers.
        return {};
    }
}

bool hasId(const Json& value) {
    return value.is_string() && !value.get_ref<const std::string&>().empty();
}
} // namespace

std::string normalizeLinkTarget(std::string target) {
    constexpr std::pair<std::string_view, std::string_view> wrappers[] = {
        {"\"", "\""}, {"'", "'"}, {"“", "”"}, {"”", "”"}, {"<", ">"}, {"＜", "＞"}
    };
    target = trimLink(std::move(target));
    while (true) {
        bool removed = false;
        for (const auto& [open, close] : wrappers) {
            if (target.size() >= open.size() + close.size() && target.starts_with(open) && target.ends_with(close)) {
                target = trimLink(target.substr(open.size(), target.size() - open.size() - close.size()));
                removed = true;
                break;
            }
        }
        if (!removed) break;
    }
    if (!lowerAscii(target).starts_with("file:")) return target;
    std::string_view rest(target);
    rest.remove_prefix(5);
    rest = rest.substr(0, rest.find_first_of("?#"));
    std::string_view host;
    if (rest.starts_with("//")) {
        rest.remove_prefix(2);
        const auto slash = rest.find('/');
        host = rest.substr(0, slash);
        rest = slash == rest.npos ? std::string_view{} : rest.substr(slash);
    }

    std::string path = percentDecode(rest);
    const auto drive = path.find_first_not_of('/');
    if (drive != path.npos && drive + 1 < path.size()
        && ((path[drive] >= 'a' && path[drive] <= 'z') || (path[drive] >= 'A' && path[drive] <= 'Z'))
        && (path[drive + 1] == ':' || path[drive + 1] == '|')) {
        path.erase(0, drive);
        path[1] = ':';
        if (path[0] >= 'a' && path[0] <= 'z') path[0] = static_cast<char>(path[0] - 'a' + 'A');
    }
    std::replace(path.begin(), path.end(), '/', '\\');
    if (!host.empty() && lowerAscii(host) != "localhost") path = "\\\\" + std::string(host) + path;
    return path;
}

void validateLinkTarget(std::string_view kind, std::string_view target, bool checkExists) {
    if (kind == "url") {
        checkWebUrl(target);
        return;
    }
    auto path = pathFromUtf8(target);
    const auto windowsPath = lowerAscii(target);
    if (!path.is_absolute() || windowsPath.starts_with("\\\\.\\") || windowsPath.starts_with("//./"))
        throw AppError("ファイルやフォルダーのリンク先には絶対パスを指定してください。");
    const auto relative = pathUtf8(path.relative_path());
    if (relative.find(':') != relative.npos)
        throw AppError("実行可能なファイル形式は開けません。");

    if (kind == "file") {
        constexpr std::string_view executableSuffixes[] = {
            ".exe", ".com", ".bat", ".cmd", ".msi", ".msp", ".scr", ".pif", ".hta", ".cpl",
            ".msc", ".jar", ".lnk", ".url", ".reg", ".ps1", ".psm1", ".psd1", ".vbs", ".vbe",
            ".js", ".jse", ".wsf", ".wsh", ".scf", ".sh", ".bash", ".py", ".pyw", ".app",
            ".command", ".desktop", ".dll", ".sys"
        };
        auto name = pathUtf8(path.filename());
        const auto last = name.find_last_not_of(" .");
        if (last != name.npos) name.resize(last + 1);
        const auto suffix = lowerAscii(pathUtf8(pathFromUtf8(name).extension()));
        if (std::find(std::begin(executableSuffixes), std::end(executableSuffixes), suffix) != std::end(executableSuffixes))
            throw AppError("実行可能なファイル形式は開けません。");
    }
    if (!checkExists) return;
    std::error_code error;
    const auto status = fs::status(path, error);
    if (error || !fs::exists(status))
        throw AppError("リンク先が見つかりません。移動または削除されている可能性があります。");
    if (kind == "file" && !fs::is_regular_file(status)) throw AppError("リンク先はファイルではありません。");
    if (kind == "folder" && !fs::is_directory(status)) throw AppError("リンク先はフォルダーではありません。");
}

Json Store::createComment(const Json& body) {
    const auto taskId = id(get(body, "task_id"), "タスクID");
    const auto content = text(get(body, "body"), "コメント", 10000, true);
    const auto commentId = newId();
    auto db = connect();
    Transaction transaction(db);
    task(db, taskId);
    db.execute("INSERT INTO comments(id,task_id,body,created_at) VALUES(?,?,?,?)",
               {commentId, taskId, content, nowIso()});
    auto result = db.one("SELECT * FROM comments WHERE id=?", {commentId});
    transaction.commit();
    return result;
}

Json Store::createLink(const Json& body) {
    Json taskId = get(body, "task_id"), projectId = get(body, "project_id");
    const bool hasTask = hasId(taskId), hasProject = hasId(projectId);
    if (hasTask == hasProject) throw AppError("タスクIDまたはリストIDのどちらか一方を指定してください。");
    taskId = hasTask ? Json(id(taskId, "タスクID")) : Json(nullptr);
    projectId = hasProject ? Json(id(projectId, "リストID")) : Json(nullptr);
    const auto label = text(get(body, "label"), "リンク名", 200, true);
    const auto target = normalizeLinkTarget(text(get(body, "target"), "リンク先", 4000, true));
    const auto rawKind = get(body, "kind");
    if (rawKind != "url" && rawKind != "file" && rawKind != "folder")
        throw AppError("リンクの種類が正しくありません。");
    auto kind = rawKind.get<std::string>();
    if (isWebUrl(target)) {
        kind = "url";
    } else if (kind != "url") {
        std::error_code error;
        const auto status = fs::status(pathFromUtf8(target), error);
        if (!error && fs::is_directory(status)) kind = "folder";
        if (!error && fs::is_regular_file(status)) kind = "file";
    }
    validateLinkTarget(kind, target, false);

    const auto linkId = newId();
    auto db = connect();
    Transaction transaction(db);
    if (hasTask) task(db, taskId.get_ref<const std::string&>());
    if (projectId == Json(unassignedId)) ensureTaskList(db, unassignedId);
    if (hasProject) project(db, projectId.get_ref<const std::string&>());
    db.execute("INSERT INTO links(id,project_id,task_id,label,target,kind,created_at) VALUES(?,?,?,?,?,?,?)",
               {linkId, projectId, taskId, label, target, kind, nowIso()});
    auto result = db.one("SELECT * FROM links WHERE id=?", {linkId});
    transaction.commit();
    return result;
}

void Store::deleteLink(std::string_view linkId) {
    const auto checkedId = id(Json(linkId), "リンクID");
    auto db = connect();
    Transaction transaction(db);
    if (!db.execute("DELETE FROM links WHERE id=?", {checkedId})) throw AppError("リンクが見つかりません。", 404);
    transaction.commit();
}

Json Store::link(std::string_view linkId) {
    auto db = connect();
    auto result = db.one("SELECT * FROM links WHERE id=?", {linkId});
    if (result.is_null()) throw AppError("リンクが見つかりません。", 404);
    return result;
}
} // namespace ttm