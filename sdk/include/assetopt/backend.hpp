#pragma once

#include "assetopt/replay_index.hpp"
#include "assetopt/scene.hpp"

#include <span>
#include <string_view>

namespace assetopt {

struct SimplifierTrace {
    std::vector<Vec3> normalized_positions;
    std::vector<Index> input_indices, output_indices;
    std::vector<unsigned char> explicit_locks;
};

struct ReplayOptions {
    std::span<const unsigned char> fixed_vertices{};
    std::span<const unsigned char> provenance_vertices{};
    std::span<const Index> components{};
    bool local_guard{};
    std::function<void()> checkpoint{};
};

struct SimplificationTuning {
    std::span<const Index> additional_locks{};
    bool preserve_folds{};
    bool regularize_light{};
    SimplifierTrace* trace{};
    bool guarded_replay{};
    bool permissive_with_protected_seams{}; // Diagnostic comparison only.
    const ReplayOptions *replay_options{};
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
    std::size_t guarded_collapses{};
    std::vector<unsigned char> locked_wedges;
    ReplayCounters replay{};
    std::vector<Index> face_origins{};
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
