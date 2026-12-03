#pragma once
#include "assetopt/scene.hpp"
#include <nlohmann/json.hpp>
namespace assetopt {
// The caller checks the material, scene profile and global contacts before and
// after placement.
Primitive place_component(const Primitive &input, const std::string &method,
                          double ratio, nlohmann::json &metrics);
} // namespace assetopt
