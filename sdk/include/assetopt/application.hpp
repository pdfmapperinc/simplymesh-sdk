#pragma once

#include <filesystem>
#include <string>
#include <vector>

namespace assetopt {

std::string utf8(const std::filesystem::path& path);
int run_application(const std::vector<std::string>& arguments, bool worker);

}
