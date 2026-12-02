#pragma once

#include "assetopt/backend.hpp"
#include "assetopt/glb.hpp"
#include "assetopt/quality.hpp"

namespace assetopt {

// Offline experiment. Only this diagnostic entry point serializes rejected geometry
// into its private staging directory. It publishes measurements, never a candidate.
nlohmann::json diagnose_reduction(const std::filesystem::path& input, const std::filesystem::path& scratch,
                                  double ratio, const std::string& strategy, const QualityLimits& limits);

} // namespace assetopt
