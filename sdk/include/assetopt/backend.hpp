#pragma once

#include "assetopt/scene.hpp"

#include <span>
#include <string_view>

namespace assetopt {

struct SimplificationTuning {
    std::span<const Index> additional_locks{};
    bool preserve_folds{};
    bool regularize_light{};
};

struct SimplificationLocks {
    std::size_t boundary{};
    std::size_t extrema{};
    std::size_t render_splits{};
    std::size_t additional{};
    std::size_t total{};
};

struct Simplification {
    Primitive primitive;
    float estimated_error{};
    SimplificationLocks locks;
};

class SimplificationBackend {
public:
    virtual ~SimplificationBackend() = default;
    virtual std::string_view name() const = 0;
    virtual Simplification simplify(const Primitive& input, std::size_t target_triangles,
                                    float relative_error, const SimplificationTuning& tuning = {}) const = 0;
};

const SimplificationBackend& cpu_backend();

}
