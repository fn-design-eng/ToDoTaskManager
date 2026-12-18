#include "api.hpp"

#include <windows.h>
#include <fcntl.h>
#include <io.h>
#include <iostream>

int wmain(int argc, wchar_t** argv) {
    // Keep the driver's newline-delimited protocol in UTF-8 on Windows.
    _setmode(_fileno(stdin), _O_BINARY);
    _setmode(_fileno(stdout), _O_BINARY);
    std::optional<ttm::fs::path> directory, explicitPath, legacyDirectory;
    bool demo = false;
    for (int i = 1; i < argc; ++i) {
        const std::wstring_view argument(argv[i]);
        if (argument == L"--demo") demo = true;
        else if (argument == L"--app-dir" && i + 1 < argc) directory = argv[++i];
        else if (argument == L"--legacy-dir" && i + 1 < argc) legacyDirectory = argv[++i];
        else if (argument == L"--db" && i + 1 < argc) explicitPath = argv[++i];
        else return 2;
    }
    if (!directory || (explicitPath && demo)) return 2;
    try {
        ttm::Store store(*directory, explicitPath, demo, legacyDirectory);
        std::string line;
        while (std::getline(std::cin, line)) {
            ttm::ApiReply reply{400, {{"error", "リクエストが正しくありません。"}}};
            try {
                const auto request = ttm::parseBody(line);
                reply = ttm::handleApi(store, request.at("method").get<std::string>(),
                                       request.at("path").get<std::string>(),
                                       ttm::get(request, "body", ttm::Json::object()), {});
            } catch (const ttm::AppError& error) {
                reply = {error.status, {{"error", error.what()}}};
            } catch (const ttm::Json::exception&) {}
            std::cout << ttm::Json({{"status", reply.status}, {"body", std::move(reply.body)}}).dump()
                      << '\n' << std::flush;
        }
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
    return 0;
}