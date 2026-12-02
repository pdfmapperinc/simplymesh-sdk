#pragma once

#include <filesystem>
#include <string>

namespace assetopt {
std::string sha256_file(const std::filesystem::path& path);
}
