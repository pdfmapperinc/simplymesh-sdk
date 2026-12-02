#include "assetopt/backend.hpp"
#include "guarded.hpp"

#include <meshoptimizer.h>

#include <algorithm>
#include <array>
#include <cmath>

namespace assetopt {
namespace {

float weight_for(const AttributeStream& stream, unsigned component) {
    if (stream.semantic == "NORMAL") return 0.25f;
    if (stream.semantic == "TANGENT") return component == 3 ? 0.25f : 0.10f;
    if (stream.semantic.starts_with("TEXCOORD_")) return 0.20f;
    return 0.08f;
}

class CpuBackend final : public SimplificationBackend {
public:
    std::string_view name() const override { return "cpu/meshoptimizer"; }

    Simplification simplify(const Primitive& input, std::size_t target_triangles,
                            float relative_error, const SimplificationTuning& tuning) const override {
        const auto stats = measure(input);
        const double diagonal = stats.bounds.diagonal();
        Simplification result{input, 0.0f, {}, 0, {}};
        if (target_triangles >= stats.triangles || diagonal == 0.0 || stats.degenerate_triangles ||
            stats.nonmanifold_edges || stats.inconsistent_winding_edges) return result;

        std::array<Index, 6> extremes{};
        extremes.fill(input.corners.front().vertex);
        std::vector<unsigned> wedge_counts(input.positions.size());
        std::vector<Index> wedge_vertex(input.wedge_count, std::numeric_limits<Index>::max());
        std::vector<Index> indices;
        indices.reserve(input.corners.size());
        for (const auto corner : input.corners) {
            indices.push_back(corner.wedge);
            if (wedge_vertex[corner.wedge] != std::numeric_limits<Index>::max()) continue;
            wedge_vertex[corner.wedge] = corner.vertex;
            ++wedge_counts[corner.vertex];
            for (std::size_t axis = 0; axis < 3; ++axis) {
                const float x = input.positions[corner.vertex][axis];
                if (x < input.positions[extremes[axis]][axis]) extremes[axis] = corner.vertex;
                if (x > input.positions[extremes[axis + 3]][axis]) extremes[axis + 3] = corner.vertex;
            }
        }

        std::vector<bool> border(input.positions.size());
        std::vector<bool> extrema(input.positions.size());
        std::vector<bool> additional(input.positions.size());
        for (const auto vertex : extremes) extrema[vertex] = true;
        for (const auto vertex : tuning.additional_locks) {
            if (vertex >= input.positions.size()) throw InputError("invalid simplifier lock index");
            additional[vertex] = true;
        }
        for (const auto& [edge, use] : edge_incidence(input)) {
            if (use.count == 1) {
                border[edge.first] = border[edge.second] = true;
            }
        }
        std::vector<unsigned char> locks(input.wedge_count);
        std::vector<Vec3> positions(input.wedge_count);
        for (std::size_t i = 0; i < input.wedge_count; ++i) {
            const auto vertex = wedge_vertex[i];
            if (vertex == std::numeric_limits<Index>::max()) continue;
            const auto& source = input.positions[vertex];
            for (std::size_t axis = 0; axis < 3; ++axis) {
                positions[i][axis] = static_cast<float>((double(source[axis]) -
                    (stats.bounds.min[axis] + stats.bounds.max[axis]) * 0.5) / diagonal);
            }
            const bool render_split = wedge_counts[vertex] > 1;
            const bool locked = border[vertex] || extrema[vertex] || additional[vertex] ||
                (render_split && !tuning.permissive_with_protected_seams);
            result.locks.boundary += border[vertex];
            result.locks.extrema += extrema[vertex];
            result.locks.additional += additional[vertex];
            result.locks.render_splits += render_split;
            result.locks.total += locked;
            if (locked) locks[i] = meshopt_SimplifyVertex_Lock;
            else if (render_split) locks[i] = meshopt_SimplifyVertex_Protect;
        }

        std::vector<float> weights;
        std::vector<const AttributeStream*> streams;
        for (const auto& stream : input.attributes) {
            if (weights.size() + stream.width > 32) return result;
            for (unsigned i = 0; i < stream.width; ++i) weights.push_back(weight_for(stream, i));
            streams.push_back(&stream);
        }
        std::vector<float> attributes;
        attributes.reserve(input.wedge_count * weights.size());
        for (std::size_t i = 0; i < input.wedge_count; ++i) {
            for (const auto* stream : streams) {
                const auto& value = stream->values[i];
                attributes.insert(attributes.end(), value.begin(), value.begin() + stream->width);
            }
        }
        std::vector<Index> simplified(indices.size());
        unsigned options = meshopt_SimplifyLockBorder | meshopt_SimplifyErrorAbsolute;
        if (tuning.permissive_with_protected_seams) options |= meshopt_SimplifyPermissive;
        if (tuning.preserve_folds) options |= meshopt_SimplifyPreserveFolds;
        if (tuning.regularize_light) options |= meshopt_SimplifyRegularizeLight;
        const auto count = meshopt_simplifyWithAttributes(simplified.data(), indices.data(), indices.size(),
            positions.front().data(), positions.size(), sizeof(Vec3),
            attributes.empty() ? nullptr : attributes.data(), weights.size() * sizeof(float),
            weights.empty() ? nullptr : weights.data(), weights.size(), locks.data(),
            std::max(std::size_t{1}, target_triangles) * 3, relative_error,
            options, &result.estimated_error);
        if (tuning.trace) {
            tuning.trace->normalized_positions = positions;
            tuning.trace->input_indices = indices;
            tuning.trace->output_indices.assign(simplified.begin(), simplified.begin() + count);
            tuning.trace->explicit_locks = locks;
        }
        if (!count) return result;
        result.primitive.corners.clear();
        result.primitive.corners.reserve(count);
        for (std::size_t i = 0; i < count; ++i) {
            const auto wedge = simplified[i];
            result.primitive.corners.push_back({wedge_vertex[wedge], wedge});
        }
        if (tuning.guarded_replay) {
            result.primitive = replay_safe_collapses(input, result.primitive, locks,
                relative_error * diagonal, target_triangles, result, tuning.replay_options);
        }
        result.locked_wedges = std::move(locks);
        return result;
    }
};

}

const SimplificationBackend& cpu_backend() {
    static const CpuBackend backend;
    return backend;
}

}
