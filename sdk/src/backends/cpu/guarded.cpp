#include "guarded.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <numeric>
#include <optional>
#include <set>
#include <tuple>

namespace assetopt {
namespace {
using Triangle = std::array<Index, 3>;
using Point = std::array<double, 3>;

Point delta(const Vec3 &a, const Vec3 &b) {
    return {double(a[0]) - b[0], double(a[1]) - b[1], double(a[2]) - b[2]};
}
double dot(const Point &a, const Point &b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }
Point normal(const Triangle &face, const std::vector<Vec3> &p) {
    const auto a = delta(p[face[1]], p[face[0]]), b = delta(p[face[2]], p[face[0]]);
    return {a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]};
}
constexpr Index unused = std::numeric_limits<Index>::max();
struct LocalMesh {
    std::vector<Triangle> faces;
    std::vector<std::set<Index>> incident;
    const std::vector<Vec3> &positions;

    std::set<Index> neighbors(Index v) const {
        std::set<Index> ring;
        for (auto f : incident[v])
            for (auto x : faces[f])
                if (x != v)
                    ring.insert(x);
        return ring;
    }

    bool permits(Index from, Index to, double plane_limit, ReplayCounters &counts) const {
        auto reject = [](std::size_t &count) {
            ++count;
            return false;
        };
        if (incident[from].size() > 64 || incident[to].size() > 64)
            return reject(counts.valence);
        const auto a = neighbors(from), b = neighbors(to);
        std::vector<Index> common;
        std::ranges::set_intersection(a, b, std::back_inserter(common));
        if (common.size() != 2)
            return reject(counts.link);
        std::set<Index> opposite;
        const auto step = delta(positions[to], positions[from]);
        // Check the full link (including opposite edges of a tetrahedron),
        // and every surviving face in the moved fan against a flip/plane bound.
        std::set<Triangle> existing;
        for (auto f : incident[to]) {
            auto key = faces[f];
            std::ranges::sort(key);
            existing.insert(key);
        }
        unsigned removed = 0;
        for (auto f : incident[from]) {
            auto tri = faces[f];
            const auto n = normal(tri, positions);
            const auto length = std::sqrt(dot(n, n));
            if (length == 0)
                return reject(counts.degenerate);
            if (std::abs(dot(n, step)) > plane_limit * length)
                return reject(counts.plane);
            if (std::ranges::find(tri, to) != tri.end()) {
                ++removed;
                for (auto x : tri)
                    if (x != from && x != to)
                        opposite.insert(x);
                continue;
            }
            std::ranges::replace(tri, from, to);
            const auto m = normal(tri, positions);
            if (dot(m, m) == 0)
                return reject(counts.degenerate);
            if (dot(n, m) <= 0.966 * length * std::sqrt(dot(m, m)))
                return reject(counts.inversion);
            std::ranges::sort(tri);
            if (!existing.insert(tri).second)
                return reject(counts.link);
        }
        if (removed != 2)
            return reject(counts.nonmanifold);
        return std::ranges::equal(common, opposite) || reject(counts.link);
    }

    std::vector<FaceEdit> propose(Index from, Index to) const {
        std::vector<FaceEdit> patch;
        for (auto f : incident[from]) {
            auto tri = faces[f];
            const bool removed = std::ranges::find(tri, to) != tri.end();
            std::ranges::replace(tri, from, to);
            patch.push_back({f, tri, removed});
        }
        return patch;
    }

    void apply(Index from, Index to, std::span<const FaceEdit> patch) {
        for (const auto &edit : patch) {
            auto &tri = faces[edit.slot];
            if (edit.removed) {
                for (auto v : tri)
                    incident[v].erase(edit.slot);
                tri.fill(unused);
            } else {
                // Transfer the existing set node without allocating mid-commit.
                incident[to].insert(incident[from].extract(edit.slot));
                tri = edit.after;
            }
        }
    }
};
} // namespace

Primitive replay_safe_collapses(const Primitive &reference, const Primitive &proposal,
                                std::span<const unsigned char> locks, double plane_distance, std::size_t target,
                                Simplification &result_data, const ReplayOptions *options) {
    using Clock = std::chrono::steady_clock;
    const auto start = Clock::now();
    auto &stats = result_data.replay;
    const auto stop = [&](std::string reason) {
        stats.stop = std::move(reason);
        stats.total_ms = std::chrono::duration<double, std::milli>(Clock::now() - start).count();
    };
    if (!reference.attributes.empty() && !options)
        throw InputError("legacy replay requires position-only geometry");
    if (options &&
        ((!options->fixed_vertices.empty() && options->fixed_vertices.size() != reference.positions.size()) ||
         (!options->provenance_vertices.empty() &&
          options->provenance_vertices.size() != reference.positions.size())))
        throw InputError("invalid replay vertex map");
    LocalMesh mesh{{}, std::vector<std::set<Index>>(reference.positions.size()), reference.positions};
    std::vector<Index> wedge(reference.positions.size(), unused);
    for (std::size_t i = 0; i < reference.corners.size(); i += 3) {
        Triangle face{};
        for (std::size_t k = 0; k < 3; ++k) {
            const auto c = reference.corners[i + k];
            if (wedge[c.vertex] != unused && wedge[c.vertex] != c.wedge) {
                stop("multiple_wedges");
                return reference;
            }
            wedge[c.vertex] = c.wedge;
            face[k] = c.vertex;
            mesh.incident[c.vertex].insert(static_cast<Index>(i / 3));
        }
        mesh.faces.push_back(face);
    }
    std::vector<bool> survivor(reference.positions.size());
    for (auto c : proposal.corners)
        survivor[c.vertex] = true;
    std::vector<std::tuple<double, Index, Index>> moves;
    for (Index v = 0; v < wedge.size(); ++v) {
        if (wedge[v] == unused || survivor[v])
            continue;
        for (auto other : mesh.neighbors(v)) {
            if (!survivor[other])
                continue;
            const auto d = delta(reference.positions[v], reference.positions[other]);
            moves.emplace_back(dot(d, d), v, other);
        }
    }
    std::ranges::sort(moves);
    auto remaining = mesh.faces.size();
    std::vector<Index> origins(mesh.faces.size());
    std::iota(origins.begin(), origins.end(), Index{});
    std::vector<bool> seen(wedge.size());
    try {
        std::optional<ReplayIndex> index;
        if (options && options->local_guard)
            index.emplace(reference, options->components, stats, options->checkpoint);
        for (auto [distance, from, to] : moves) {
            (void)distance;
            if (remaining <= target || remaining < 3)
                break;
            if (options && options->checkpoint && !(stats.proposed % 128))
                options->checkpoint();
            ++stats.proposed;
            if (mesh.incident[from].empty()) {
                ++stats.obsolete;
                continue;
            }
            if (seen[from])
                ++stats.reconsidered;
            seen[from] = true;
            if (options && !options->provenance_vertices.empty() && options->provenance_vertices[from]) {
                ++stats.provenance;
                continue;
            }
            if (locks[wedge[from]] ||
                (options && !options->fixed_vertices.empty() && options->fixed_vertices[from])) {
                ++stats.protection;
                continue;
            }
            if (!mesh.permits(from, to, plane_distance, stats))
                continue;
            const auto patch = mesh.propose(from, to);
            if (index) {
                auto contact = index->assess(patch);
                if (contact == LocalContact::forbidden) {
                    ++stats.intersections;
                    continue;
                }
                if (contact == LocalContact::uncertain) {
                    ++stats.uncertain;
                    continue;
                }
                if (contact == LocalContact::degenerate) {
                    ++stats.degenerate;
                    continue;
                }
            }
            mesh.apply(from, to, patch);
            for (const auto &edit : patch)
                origins[edit.slot] = unused;
            if (index)
                index->apply(patch);
            remaining -= 2;
            ++stats.accepted;
        }
        if (index)
            index->poll();
    } catch (const ReplayLimit &limit) {
        stop(limit.reason);
        return reference; // discard the private partial transaction
    }
    result_data.guarded_collapses = stats.accepted;
    stop(remaining <= target ? "target_reached" : "proposal_edges_exhausted");
    Primitive result = reference;
    result.corners.clear();
    for (Index f = 0; f < mesh.faces.size(); ++f) {
        const auto &face = mesh.faces[f];
        if (face[0] == unused)
            continue;
        result_data.face_origins.push_back(origins[f]);
        for (auto v : face)
            result.corners.push_back({v, wedge[v]});
    }
    return result;
}
} // namespace assetopt
