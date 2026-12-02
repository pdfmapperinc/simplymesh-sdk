#include "guarded.hpp"

#include <algorithm>
#include <cmath>
#include <set>
#include <tuple>

namespace assetopt {
namespace {
using Triangle = std::array<Index, 3>;
using Point = std::array<double, 3>;

Point delta(const Vec3& a, const Vec3& b) { return {double(a[0]) - b[0], double(a[1]) - b[1], double(a[2]) - b[2]}; }
double dot(const Point& a, const Point& b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }
Point normal(const Triangle& face, const std::vector<Vec3>& p) {
    const auto a = delta(p[face[1]], p[face[0]]), b = delta(p[face[2]], p[face[0]]);
    return {a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]};
}
constexpr Index unused = std::numeric_limits<Index>::max();
struct LocalMesh {
    std::vector<Triangle> faces;
    std::vector<std::set<Index>> incident;
    const std::vector<Vec3>& positions;

    std::set<Index> neighbors(Index v) const {
        std::set<Index> ring;
        for (auto f : incident[v])
            for (auto x : faces[f])
                if (x != v) ring.insert(x);
        return ring;
    }

    bool permits(Index from, Index to, double plane_limit) const {
        if (incident[from].empty() || incident[from].size() > 64 || incident[to].size() > 64) return false;
        const auto a = neighbors(from), b = neighbors(to);
        std::vector<Index> common;
        std::ranges::set_intersection(a, b, std::back_inserter(common));
        if (common.size() != 2) return false;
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
            if (length == 0 || std::abs(dot(n, step)) > plane_limit * length) return false;
            if (std::ranges::find(tri, to) != tri.end()) {
                ++removed;
                for (auto x : tri)
                    if (x != from && x != to) opposite.insert(x);
                continue;
            }
            std::ranges::replace(tri, from, to);
            const auto m = normal(tri, positions);
            if (dot(n, m) <= 0.966 * length * std::sqrt(dot(m, m))) return false;
            std::ranges::sort(tri);
            if (!existing.insert(tri).second) return false;
        }
        return removed == 2 && std::ranges::equal(common, opposite);
    }

    void collapse(Index from, Index to) {
        const auto fan = incident[from];
        for (auto f : fan) {
            auto& tri = faces[f];
            if (std::ranges::find(tri, to) != tri.end()) {
                for (auto v : tri)
                    incident[v].erase(f);
                tri.fill(unused);
            } else {
                std::ranges::replace(tri, from, to);
                incident[to].insert(f);
            }
        }
        incident[from].clear();
    }
};
} // namespace

Primitive replay_safe_collapses(const Primitive& reference, const Primitive& proposal,
                                std::span<const unsigned char> locks, double plane_distance, std::size_t target,
                                std::size_t& accepted) {
    if (!reference.attributes.empty()) throw InputError("guarded replay requires position-only geometry");
    LocalMesh mesh{{}, std::vector<std::set<Index>>(reference.positions.size()), reference.positions};
    std::vector<Index> wedge(reference.positions.size(), unused);
    for (std::size_t i = 0; i < reference.corners.size(); i += 3) {
        Triangle face{};
        for (std::size_t k = 0; k < 3; ++k) {
            const auto c = reference.corners[i + k];
            if (wedge[c.vertex] != unused && wedge[c.vertex] != c.wedge) return reference;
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
        if (wedge[v] == unused || survivor[v] || locks[wedge[v]] || mesh.incident[v].size() > 64) continue;
        for (auto other : mesh.neighbors(v)) {
            if (!survivor[other]) continue;
            const auto d = delta(reference.positions[v], reference.positions[other]);
            moves.emplace_back(dot(d, d), v, other);
        }
    }
    std::ranges::sort(moves);
    auto remaining = mesh.faces.size();
    for (auto [distance, from, to] : moves) {
        if (remaining <= target || remaining < 3) break;
        if (mesh.permits(from, to, plane_distance)) {
            mesh.collapse(from, to);
            remaining -= 2;
            ++accepted;
        }
    }
    Primitive result = reference;
    result.corners.clear();
    for (const auto& face : mesh.faces) {
        if (face[0] == unused) continue;
        for (auto v : face)
            result.corners.push_back({v, wedge[v]});
    }
    return result;
}
} // namespace assetopt
