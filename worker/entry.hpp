#pragma once

#include "assetopt/application.hpp"

#ifdef _WIN32
#define AO_ENTRY(worker) int wmain(int argc, wchar_t** argv)
#else
#define AO_ENTRY(worker) int main(int argc, char** argv)
#endif

template <typename Char>
int assetopt_entry(int argc, Char** argv, bool worker) {
    std::vector<std::string> arguments;
    for (int i = 1; i < argc; ++i) arguments.push_back(assetopt::utf8(std::filesystem::path(argv[i])));
    return assetopt::run_application(arguments, worker);
}
