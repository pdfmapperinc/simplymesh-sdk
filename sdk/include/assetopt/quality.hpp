#pragma once

#include "assetopt/scene.hpp"

namespace assetopt {

struct QualityLimits {
    double p95;
    double maximum;
    double uv_p95{0.015};
    double normal_p95_degrees{20.0};
};

struct QualityMetrics {
    std::size_t samples{};
    double p95{};
    double p99{};
    std::array<double, 2> directional_p95{};
    double maximum{};
    double rms{};
    double bounds_delta{};
    double uv_p95{};
    double normal_p95_degrees{};
    bool has_uv{};
    bool has_normals{};
    std::vector<std::string> violations;
};

QualityMetrics compare(const Primitive& reference, const Primitive& candidate, const QualityLimits& limits);

}
