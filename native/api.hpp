#pragma once

#include "store.hpp"
#include <functional>

namespace ttm {
inline constexpr std::size_t maxBodyBytes = 20 * 1024 * 1024;

struct ApiReply {
    int status;
    Json body;
};

using OpenLink = std::function<bool(std::string_view)>;

ApiReply handleApi(Store& store, std::string_view method, std::string_view path,
                   const Json& body, const OpenLink& openLink);
Json parseBody(std::string_view raw);
} // namespace ttm