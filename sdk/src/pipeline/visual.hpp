#pragma once

#include <array>
#include <chrono>
#include <filesystem>
#include <functional>
#include <nlohmann/json.hpp>

namespace assetopt {
inline constexpr std::array<double, 4> silhouette_limits{0.995, 0.985, 0.97, 0.94};

class VisualProvider {
  public:
    VisualProvider(std::filesystem::path channel, std::filesystem::path package, std::chrono::seconds timeout);
    bool enabled() const { return !channel_.empty(); }
    nlohmann::json evaluate(unsigned lod, bool final, const std::filesystem::path& file,
                            const std::string& candidate_id, const std::string& digest, bool original_fallback,
                            const std::function<void()>& checkpoint);
    double wait_ms() const { return wait_ms_; }

  private:
    std::filesystem::path channel_, package_;
    std::chrono::seconds timeout_;
    unsigned sequence_{};
    double wait_ms_{};
};
} // namespace assetopt
