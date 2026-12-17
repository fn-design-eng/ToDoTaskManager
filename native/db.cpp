#include "store.hpp"

#include <windows.h>
#include <objbase.h>
#include <cstdio>
#include <algorithm>
#include <array>
#include <limits>
#include <memory>
#include <utility>

namespace ttm {
namespace {
class Statement {
public:
    Statement(sqlite3* db, std::string_view sql, const Json& args) : db_(db) {
        sqlite3_stmt* statement = nullptr;
        const int result = sqlite3_prepare_v2(db, sql.data(), static_cast<int>(sql.size()), &statement, nullptr);
        handle_.reset(statement);
        if (result != SQLITE_OK) throw DbError(db, result);
        if (!statement || !args.is_array() || args.size() != static_cast<std::size_t>(sqlite3_bind_parameter_count(statement)))
            throw std::logic_error("SQLite parameter count mismatch");

        int index = 0;
        for (const auto& arg : args) {
            ++index;
            int bound = SQLITE_MISMATCH;
            if (arg.is_null()) {
                bound = sqlite3_bind_null(statement, index);
            } else if (arg.is_string()) {
                const auto& value = arg.get_ref<const std::string&>();
                bound = sqlite3_bind_text(statement, index, value.data(), static_cast<int>(value.size()), SQLITE_TRANSIENT);
            } else if (arg.is_boolean()) {
                bound = sqlite3_bind_int(statement, index, arg.get<bool>() ? 1 : 0);
            } else if (arg.is_number_integer()) {
                if (arg.is_number_unsigned() && arg.get<std::uint64_t>() > static_cast<std::uint64_t>(std::numeric_limits<sqlite3_int64>::max()))
                    throw AppError("数値が保存できる範囲を超えています。");
                bound = sqlite3_bind_int64(statement, index, arg.get<sqlite3_int64>());
            } else if (arg.is_number_float()) {
                bound = sqlite3_bind_double(statement, index, arg.get<double>());
            }
            if (bound != SQLITE_OK) throw DbError(db, bound);
        }
    }

    bool next() {
        const int result = sqlite3_step(handle_.get());
        if (result == SQLITE_ROW) return true;
        if (result == SQLITE_DONE) return false;
        throw DbError(db_, result);
    }

    Json row() const {
        Json row = Json::object();
        auto* statement = handle_.get();
        const int columns = sqlite3_column_count(statement);
        for (int i = 0; i < columns; ++i) {
            const auto key = sqlite3_column_name(statement, i);
            switch (sqlite3_column_type(statement, i)) {
            case SQLITE_NULL:
                row[key] = nullptr;
                break;
            case SQLITE_INTEGER:
                row[key] = sqlite3_column_int64(statement, i);
                break;
            case SQLITE_FLOAT:
                row[key] = sqlite3_column_double(statement, i);
                break;
            case SQLITE_TEXT: {
                const auto value = sqlite3_column_text(statement, i);
                if (!value) throw DbError(db_, SQLITE_NOMEM);
                row[key] = std::string(reinterpret_cast<const char*>(value),
                                       static_cast<std::size_t>(sqlite3_column_bytes(statement, i)));
                break;
            }
            default:
                throw DbError(db_, SQLITE_MISMATCH);
            }
        }
        return row;
    }

private:
    struct Finalize { void operator()(sqlite3_stmt* statement) const { sqlite3_finalize(statement); } };
    sqlite3* db_;
    std::unique_ptr<sqlite3_stmt, Finalize> handle_;
};

std::size_t utf8Length(std::string_view value) {
    return static_cast<std::size_t>(std::count_if(value.begin(), value.end(),
        [](unsigned char byte) { return (byte & 0xc0) != 0x80; }));
}

bool pythonWhitespace(wchar_t unit) {
    return (unit >= 9 && unit <= 13) || (unit >= 0x1c && unit <= 0x20)
        || unit == 0x85 || unit == 0xa0 || unit == 0x1680
        || (unit >= 0x2000 && unit <= 0x200a) || unit == 0x2028 || unit == 0x2029
        || unit == 0x202f || unit == 0x205f || unit == 0x3000;
}

std::string trim(std::string_view value) {
    const auto wide = widen(value);
    const auto begin = std::find_if_not(wide.begin(), wide.end(), pythonWhitespace);
    const auto end = std::find_if_not(wide.rbegin(), wide.rend(), pythonWhitespace).base();
    return begin < end ? utf8(std::wstring_view(begin, end)) : std::string{};
}

template<class Char>
int decimal(std::basic_string_view<Char> value) {
    if (value.empty() || value.size() > 4) return -1;
    int result = 0;
    for (const auto digit : value) {
        if (digit < '0' || digit > '9') return -1;
        result = result * 10 + static_cast<int>(digit - '0');
    }
    return result;
}

int hexDigit(unsigned char c) {
    if (c >= '0' && c <= '9') return c - '0';
    if (c >= 'a' && c <= 'f') return c - 'a' + 10;
    if (c >= 'A' && c <= 'F') return c - 'A' + 10;
    return -1;
}

char asciiLower(char c) {
    return c >= 'A' && c <= 'Z' ? static_cast<char>(c + 'a' - 'A') : c;
}

std::string lower(std::string_view text) {
    std::string result(text);
    std::transform(result.begin(), result.end(), result.begin(), asciiLower);
    return result;
}

bool validDate(std::string_view value) {
    using namespace std::chrono;
    if (value.size() < 7) return false;
    const int yearNumber = decimal(value.substr(0, 4));
    if (yearNumber < 1) return false;
    const year y(yearNumber);
    const bool extended = value[4] == '-';
    const auto remainder = value.substr(extended ? 5 : 4);
    if (remainder.starts_with("W")) {
        const auto weekText = remainder.substr(1, 2);
        if (weekText.size() != 2) return false;
        const int week = decimal(weekText);
        int day = 1;
        if (remainder.size() != 3) {
            if (extended && (remainder.size() != 5 || remainder[3] != '-')) return false;
            if (!extended && remainder.size() != 4) return false;
            day = decimal(remainder.substr(extended ? 4 : 3));
        }
        if (week < 1 || week > 53 || day < 1 || day > 7) return false;
        const sys_days january4 = y / January / 4;
        const sys_days nextJanuary4 = (y + years(1)) / January / 4;
        const auto start = january4 - days(weekday(january4).iso_encoding() - 1);
        const auto next = nextJanuary4 - days(weekday(nextJanuary4).iso_encoding() - 1);
        const auto date = start + days((week - 1) * 7 + day - 1);
        return date < next && int(year_month_day(date).year()) <= 9999;
    }
    if (extended ? (value.size() != 10 || value[7] != '-') : value.size() != 8) return false;
    const int m = decimal(value.substr(extended ? 5 : 4, 2));
    const int d = decimal(value.substr(extended ? 8 : 6, 2));
    return m > 0 && d > 0 && (y / month(static_cast<unsigned>(m)) / day(static_cast<unsigned>(d))).ok();
}

bool validClock(std::string_view value, bool offset) {
    const auto dot = value.find_first_of(".,");
    std::string_view clock = value.substr(0, dot);
    if (dot != value.npos) {
        const auto fraction = value.substr(dot + 1);
        if (fraction.empty() || fraction.find_first_not_of("0123456789") != fraction.npos) return false;
    }
    const bool colon = clock.find(':') != clock.npos;
    if (colon && clock.size() != 5 && clock.size() != 8) return false;
    if (!colon && clock.size() != 2 && clock.size() != 4 && clock.size() != 6) return false;
    if (colon && (clock[2] != ':' || (clock.size() == 8 && clock[5] != ':'))) return false;
    const int hours = decimal(clock.substr(0, 2));
    const int minutes = clock.size() > 2 ? decimal(clock.substr(colon ? 3 : 2, 2)) : 0;
    const std::size_t secondOffset = colon ? 6 : 4;
    const int seconds = clock.size() > secondOffset ? decimal(clock.substr(secondOffset, 2)) : 0;
    if (hours < 0 || hours > 23 || minutes < 0 || seconds < 0) return false;
    if (offset) return hours * 3600 + minutes * 60 + seconds < 86400;
    return minutes < 60 && seconds < 60;
}

bool validTime(std::string_view value) {
    if (value.ends_with('Z')) return validClock(value.substr(0, value.size() - 1), false);
    const auto sign = value.find_first_of("+-");
    return validClock(value.substr(0, sign), false)
        && (sign == value.npos || validClock(value.substr(sign + 1), true));
}
} // namespace

DbError::DbError(sqlite3* db, int result)
    : std::runtime_error(db && sqlite3_errcode(db) != SQLITE_OK ? sqlite3_errmsg(db) : sqlite3_errstr(result)), code(result) {}

Db::Db(const fs::path& path, int flags) {
    const int result = sqlite3_open_v2(pathUtf8(path).c_str(), &handle_, flags, nullptr);
    try {
        if (result != SQLITE_OK) throw DbError(handle_, result);
        sqlite3_busy_timeout(handle_, 10000);
        exec("PRAGMA foreign_keys=ON; PRAGMA trusted_schema=OFF");
    } catch (...) {
        if (handle_) sqlite3_close(handle_);
        throw;
    }
}

Db::~Db() {
    if (handle_) sqlite3_close(handle_);
}

Db::Db(Db&& other) noexcept : handle_(std::exchange(other.handle_, nullptr)) {}

void Db::exec(std::string_view sql) {
    const int result = sqlite3_exec(handle_, std::string(sql).c_str(), nullptr, nullptr, nullptr);
    if (result != SQLITE_OK) throw DbError(handle_, result);
}

int Db::execute(std::string_view sql, const Json& args) {
    Statement statement(handle_, sql, args);
    if (statement.next()) throw std::logic_error("SQLite execute returned rows");
    return sqlite3_changes(handle_);
}

Json Db::rows(std::string_view sql, const Json& args) const {
    Statement statement(handle_, sql, args);
    Json result = Json::array();
    while (statement.next()) result.push_back(statement.row());
    return result;
}

Json Db::one(std::string_view sql, const Json& args) const {
    Statement statement(handle_, sql, args);
    return statement.next() ? statement.row() : Json(nullptr);
}

Transaction::Transaction(Db& db, bool write) : db_(db) {
    db_.exec(write ? "BEGIN IMMEDIATE" : "BEGIN");
}

Transaction::~Transaction() {
    if (!committed_) {
        try { db_.exec("ROLLBACK"); } catch (...) {}
    }
}

void Transaction::commit() {
    db_.exec("COMMIT");
    committed_ = true;
}

Db Store::connect() const {
    if (recovery_) throw AppError(*recovery_, 409);
    try {
        return Db(path_, SQLITE_OPEN_READWRITE);
    } catch (const DbError&) {
        throw AppError("データベースに接続できません。保存先を確認してください。", 409);
    }
}

std::string utf8(std::wstring_view value) {
    if (value.empty()) return {};
    const int length = static_cast<int>(value.size());
    const int count = WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, value.data(), length, nullptr, 0, nullptr, nullptr);
    if (count <= 0) throw AppError("文字列をUTF-8として読み取れません。");
    std::string result(static_cast<std::size_t>(count), '\0');
    WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, value.data(), length, result.data(), count, nullptr, nullptr);
    return result;
}

std::wstring widen(std::string_view value) {
    if (value.empty()) return {};
    const int length = static_cast<int>(value.size());
    const int count = MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, value.data(), length, nullptr, 0);
    if (count <= 0) throw AppError("文字列をUTF-8として読み取れません。");
    std::wstring result(static_cast<std::size_t>(count), L'\0');
    MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, value.data(), length, result.data(), count);
    return result;
}

std::string pathUtf8(const fs::path& path) { return utf8(path.native()); }
fs::path pathFromUtf8(std::string_view path) {
    if (path.find('\0') != path.npos) throw AppError("パスに使用できない文字が含まれています。");
    return fs::path(widen(path));
}

std::string percentDecode(std::string_view value) {
    std::string decoded;
    decoded.reserve(value.size());
    for (std::size_t i = 0; i < value.size(); ++i) {
        if (value[i] == '%' && i + 2 < value.size()) {
            const int high = hexDigit(value[i + 1]);
            const int low = hexDigit(value[i + 2]);
            if (high >= 0 && low >= 0) {
                decoded.push_back(static_cast<char>(high * 16 + low));
                i += 2;
                continue;
            }
        }
        decoded.push_back(value[i]);
    }
    return decoded;
}

Json get(const Json& object, std::string_view key, Json defaultValue) {
    const auto item = object.find(key);
    return item == object.end() ? std::move(defaultValue) : *item;
}

std::string text(const Json& value, std::string_view field, std::size_t limit, bool required) {
    const auto label = "「" + std::string(field) + "」";
    if (!value.is_string()) throw AppError(label + "は文字列で指定してください。");
    std::string result = value.get<std::string>();
    if (required) {
        result = trim(result);
        if (result.empty()) throw AppError(label + "を入力してください。");
    }
    if (utf8Length(result) > limit) throw AppError(label + "は" + std::to_string(limit) + "文字以内で入力してください。");
    return result;
}

std::string id(const Json& value, std::string_view field) {
    if (value.is_string()) {
        const auto& raw = value.get_ref<const std::string&>();
        if (!raw.empty() && utf8Length(raw) <= 100) return raw;
    }
    throw AppError("「" + std::string(field) + "」が正しくありません。");
}

std::string timestamp(const Json& value, std::string_view field) {
    const auto label = "「" + std::string(field) + "」";
    if (!value.is_string() || value.get_ref<const std::string&>().empty())
        throw AppError(label + "が正しくありません。");
    const auto& raw = value.get_ref<const std::string&>();
    if (validDate(raw)) return raw;
    for (const std::size_t dateLength : {10u, 8u, 7u}) {
        if (raw.size() <= dateLength || !validDate(std::string_view(raw).substr(0, dateLength))) continue;
        std::size_t position = dateLength + 1;
        while (position < raw.size() && (static_cast<unsigned char>(raw[position]) & 0xc0) == 0x80) ++position;
        if (validTime(std::string_view(raw).substr(position))) return raw;
    }
    throw AppError(label + "はISO形式の日付時刻で指定してください。");
}

std::string dueDate(const Json& value) {
    if (value.is_null() || value == "") return {};
    if (value.is_string() && validDate(value.get_ref<const std::string&>())) return value.get<std::string>();
    throw AppError("「期限」はYYYY-MM-DD形式で指定してください。");
}

std::string color(const Json& value) {
    if (value.is_string()) {
        const auto& input = value.get_ref<const std::string&>();
        if (input.size() == 7 && input.front() == '#'
            && std::all_of(input.begin() + 1, input.end(), [](char c) { return hexDigit(c) >= 0; }))
            return lower(input);
    }
    throw AppError("色は#RRGGBB形式で指定してください。");
}

std::string nowIso() {
    SYSTEMTIME time{};
    GetSystemTime(&time);
    std::array<char, 25> buffer{};
    std::snprintf(buffer.data(), buffer.size(), "%04u-%02u-%02uT%02u:%02u:%02uZ",
                  unsigned(time.wYear), unsigned(time.wMonth), unsigned(time.wDay),
                  unsigned(time.wHour), unsigned(time.wMinute), unsigned(time.wSecond));
    return buffer.data();
}

std::string newId() {
    GUID guid{};
    if (FAILED(CoCreateGuid(&guid))) throw std::runtime_error("CoCreateGuid failed");
    std::array<wchar_t, 39> buffer{};
    StringFromGUID2(guid, buffer.data(), static_cast<int>(buffer.size()));
    return lower(utf8(std::wstring_view(buffer.data() + 1, 36)));
}

std::string systemTheme() {
    DWORD setting = 1, size = sizeof(setting);
    RegGetValueW(HKEY_CURRENT_USER, L"Software\\Microsoft\\Windows\\CurrentVersion\\Themes\\Personalize",
                 L"AppsUseLightTheme", RRF_RT_REG_DWORD, nullptr, &setting, &size);
    return setting ? "light" : "dark";
}
} // namespace ttm