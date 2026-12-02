#include "assetopt/topology.hpp"

#include <algorithm>
#include <cmath>
#include <numeric>

namespace assetopt {
namespace {

class DisjointSets {
public:
    explicit DisjointSets(std::size_t count) : parent_(count) {
        std::iota(parent_.begin(), parent_.end(), Index{0});
    }
    Index root(Index i) {
        while (parent_[i] != i) {
            parent_[i] = parent_[parent_[i]];
            i = parent_[i];
        }
        return i;
    }
    void join(Index a, Index b) {
        a = root(a);
        b = root(b);
        if (a != b) parent_[std::max(a, b)] = std::min(a, b);
    }
private:
    std::vector<Index> parent_;
};

struct TripleHash {
    template<typename T>
    std::size_t operator()(const std::array<T, 3>& value) const {
        std::size_t hash = 0;
        for (const auto v : value) hash = hash * 16777619u ^ std::hash<T>{}(v);
        return hash;
    }
};

Edge edge_key(Index a, Index b) { return {std::min(a, b), std::max(a, b)}; }

Index next_corner(const HalfEdge& half) { return half.face * 3 + (half.corner + 1) % 3; }

double length(const Vec3& a, const Vec3& b) {
    return std::hypot(double(a[0]) - b[0], double(a[1]) - b[1], double(a[2]) - b[2]);
}

Adjacency adjacency(const Primitive& p) {
    Adjacency edges;
    edges.reserve(p.corners.size() / 2);
    for (Index i = 0; i < p.corners.size() / 3; ++i) {
        for (Index j = 0; j < 3; ++j) {
            const auto from = p.corners[i * 3 + j].vertex;
            const auto to = p.corners[i * 3 + (j + 1) % 3].vertex;
            if (from != to) edges[edge_key(from, to)].push_back({i, j, from, to});
        }
    }
    return edges;
}

bool same_stream(const AttributeStream& a, Index x, Index y) {
    return a.values[x] == a.values[y];
}

bool same_oriented_triangle(const Primitive& p, Index left, Index right) {
    for (Index offset = 0; offset < 3; ++offset) {
        bool equal = true;
        for (Index j = 0; j < 3 && equal; ++j) {
            const auto a = p.corners[left * 3 + j];
            const auto b = p.corners[right * 3 + (j + offset) % 3];
            equal = a.vertex == b.vertex && std::ranges::all_of(p.attributes,
                [&](const auto& stream) { return same_stream(stream, a.wedge, b.wedge); });
        }
        if (equal) return true;
    }
    return false;
}

void analyze_wedges(const Primitive& p, MeshAnalysis& result) {
    constexpr auto absent = std::numeric_limits<Index>::max();
    std::vector<Index> fans(p.wedge_count, absent);
    std::vector<bool> shared(p.wedge_count);
    for (Index i = 0; i < p.corners.size(); ++i) {
        const auto wedge = p.corners[i].wedge;
        auto& fan = fans[wedge];
        if (fan == absent) fan = result.corner_fan[i];
        else shared[wedge] = shared[wedge] || fan != result.corner_fan[i];
    }
    result.wedge_representative.resize(p.wedge_count);
    std::iota(result.wedge_representative.begin(), result.wedge_representative.end(), Index{0});
    std::vector<bool> indexed(p.wedge_count);
    std::unordered_map<std::array<std::size_t, 3>, std::vector<Index>, TripleHash> groups;
    for (const auto c : p.corners) {
        if (indexed[c.wedge] || shared[c.wedge]) continue;
        indexed[c.wedge] = true;
        std::size_t hash = 0;
        for (const auto& stream : p.attributes) {
            for (const auto value : stream.values[c.wedge]) hash = hash * 16777619u ^ std::hash<float>{}(value);
        }
        auto& group = groups[{c.vertex, fans[c.wedge], hash}];
        const auto match = std::ranges::find_if(group, [&](Index other) {
            return std::ranges::all_of(p.attributes, [&](const auto& stream) {
                return same_stream(stream, c.wedge, other);
            });
        });
        if (match == group.end()) group.push_back(c.wedge);
        else {
            result.wedge_representative[c.wedge] = *match;
            ++result.equivalent_render_wedges;
        }
    }
}

void analyze_proximity(const Primitive& p, MeshAnalysis& result, const std::vector<bool>& used) {
    using Cell = std::array<std::int64_t, 3>;
    if (result.spatial_tolerance == 0.0) return;
    const auto tolerance = result.spatial_tolerance;
    std::unordered_map<Cell, std::vector<Index>, TripleHash> table;
    std::size_t checks = 0;
    const std::size_t check_limit = p.positions.size() * 32 + 1;
    for (Index i = 0; i < p.positions.size(); ++i) {
        if (!used[i]) continue;
        Cell key{};
        for (std::size_t j = 0; j < 3; ++j) {
            key[j] = static_cast<std::int64_t>(std::floor((p.positions[i][j] - result.geometry.bounds.min[j]) / tolerance));
        }
        for (int x = -1; x <= 1; ++x) for (int y = -1; y <= 1; ++y) for (int z = -1; z <= 1; ++z) {
            const auto found = table.find({key[0] + x, key[1] + y, key[2] + z});
            if (found == table.end()) continue;
            for (const auto other : found->second) {
                if (++checks > check_limit) {
                    result.spatial_budget_hit = true;
                    return;
                }
                result.close_vertex_pairs += length(p.positions[i], p.positions[other]) <= tolerance;
            }
        }
        table[key].push_back(i);
    }
}

std::vector<BoundaryRegion> boundaries(const Primitive& p, const Adjacency& edges) {
    std::vector<std::vector<Index>> neighbors(p.positions.size());
    for (const auto& [edge, uses] : edges) {
        if (uses.size() != 1) continue;
        neighbors[edge.first].push_back(edge.second);
        neighbors[edge.second].push_back(edge.first);
    }
    std::vector<bool> visited(neighbors.size());
    std::vector<BoundaryRegion> result;
    for (Index root = 0; root < neighbors.size(); ++root) {
        if (visited[root] || neighbors[root].empty()) continue;
        auto& region = result.emplace_back();
        region.vertices.push_back(root);
        visited[root] = true;
        region.loop = true;
        for (std::size_t i = 0; i < region.vertices.size(); ++i) {
            const auto vertex = region.vertices[i];
            region.loop = region.loop && neighbors[vertex].size() == 2;
            region.branched = region.branched || neighbors[vertex].size() > 2;
            for (const auto adjacent : neighbors[vertex]) {
                if (vertex < adjacent) {
                    ++region.edge_count;
                    region.perimeter += length(p.positions[vertex], p.positions[adjacent]);
                }
                if (!visited[adjacent]) region.vertices.push_back(adjacent);
                visited[adjacent] = true;
            }
        }
        std::ranges::sort(region.vertices);
    }
    return result;
}

}

MeshAnalysis analyze(const Primitive& p) {
    MeshAnalysis result;
    result.geometry = measure(p);
    result.edges = adjacency(p);
    const std::size_t face_count = p.corners.size() / 3;
    const double diagonal = result.geometry.bounds.diagonal();
    result.spatial_tolerance = diagonal * 1e-7;
    result.protected_vertices.resize(p.positions.size());
    std::vector<bool> used(p.positions.size());
    std::unordered_map<std::array<Index, 3>, std::vector<Index>, TripleHash> groups;
    std::vector<double> areas(face_count);
    for (Index face = 0; face < face_count; ++face) {
        const auto offset = face * 3;
        std::array key{p.corners[offset].vertex, p.corners[offset + 1].vertex, p.corners[offset + 2].vertex};
        const auto area = triangle_double_area(p, offset);
        areas[face] = area;
        if (area == 0.0) result.zero_area_faces.push_back(face);
        const double longest = std::max({length(p.positions[key[0]], p.positions[key[1]]),
            length(p.positions[key[1]], p.positions[key[2]]), length(p.positions[key[0]], p.positions[key[2]])});
        const double shape = longest > 0 ? area / (longest * longest) : 0;
        result.minimum_shape = std::min(result.minimum_shape, shape);
        result.sliver_faces += shape < 1e-4;
        for (const auto vertex : key) {
            used[vertex] = true;
            if (area <= diagonal * diagonal * 1e-14) result.protected_vertices[vertex] = true;
        }
        std::ranges::sort(key);
        auto& matches = groups[key];
        if (!matches.empty()) {
            ++result.coincident_faces;
            if (std::ranges::any_of(matches, [&](auto other) { return same_oriented_triangle(p, other, face); })) {
                result.equivalent_faces.push_back(face);
                continue;
            }
        }
        matches.push_back(face);
    }

    DisjointSets fans(p.corners.size()), faces(face_count);
    for (const auto& [edge, uses] : result.edges) {
        result.short_edges += length(p.positions[edge.first], p.positions[edge.second]) <= result.spatial_tolerance;
        if (uses.size() != 2 || uses[0].from == uses[1].from) {
            result.protected_vertices[edge.first] = true;
            result.protected_vertices[edge.second] = true;
        }
        const auto& first = uses.front();
        for (std::size_t j = 1; j < uses.size(); ++j) {
            const auto& next = uses[j];
            if (first.face == next.face) continue;
            faces.join(first.face, next.face);
            const auto a0 = first.face * 3 + first.corner;
            const auto a1 = next_corner(first);
            const bool opposite = first.from == next.to;
            const auto b0 = opposite ? next_corner(next) : next.face * 3 + next.corner;
            const auto b1 = opposite ? next.face * 3 + next.corner : next_corner(next);
            fans.join(a0, b0);
            fans.join(a1, b1);
            if (uses.size() != 2) continue;
            const auto ca = p.corners[a0], cb = p.corners[b0], da = p.corners[a1], db = p.corners[b1];
            bool uv = false, normals = false, seam = false;
            for (const auto& stream : p.attributes) {
                if (same_stream(stream, ca.wedge, cb.wedge) && same_stream(stream, da.wedge, db.wedge)) continue;
                seam = true;
                uv |= stream.semantic.starts_with("TEXCOORD_");
                normals |= stream.semantic == "NORMAL" || stream.semantic == "TANGENT";
            }
            result.seam_edges += seam;
            result.uv_seam_edges += uv;
            result.normal_seam_edges += normals;
            if (seam) {
                result.protected_vertices[edge.first] = true;
                result.protected_vertices[edge.second] = true;
            }
        }
    }
    result.corner_fan.resize(p.corners.size());
    constexpr Index unused = std::numeric_limits<Index>::max();
    std::vector<Index> first_fan(p.positions.size(), unused);
    std::vector<bool> bow_tie(p.positions.size());
    for (Index i = 0; i < p.corners.size(); ++i) {
        const auto fan = fans.root(i);
        result.corner_fan[i] = fan;
        const auto vertex = p.corners[i].vertex;
        if (areas[i / 3] == 0.0) continue;
        if (first_fan[vertex] == unused) first_fan[vertex] = fan;
        else if (first_fan[vertex] != fan) bow_tie[vertex] = true;
    }
    for (Index vertex = 0; vertex < bow_tie.size(); ++vertex) {
        if (!bow_tie[vertex]) continue;
        result.bow_ties.push_back(vertex);
        result.protected_vertices[vertex] = true;
    }
    std::vector<std::size_t> component_size(face_count);
    result.face_component.resize(face_count);
    for (Index i = 0; i < face_count; ++i) {
        const auto root = faces.root(i);
        result.face_component[i] = root;
        ++component_size[root];
    }
    for (const auto count : component_size) {
        result.edge_components += count > 0;
        result.suspicious_islands += count > 0 && count <= 4 && face_count > 32;
    }
    result.boundaries = boundaries(p, result.edges);
    analyze_wedges(p, result);
    analyze_proximity(p, result, used);
    return result;
}

void infer_exact_seams(Primitive& primitive) {
    // Start with authored render connectivity. Join only unambiguous, opposing
    // boundary edges. Coincident points alone cannot connect two vertex fans.
    std::unordered_map<Vec3, Index, TripleHash> places;
    std::vector<Index> place(primitive.positions.size());
    for (Index i = 0; i < primitive.positions.size(); ++i) {
        place[i] = places.try_emplace(primitive.positions[i], i).first->second;
    }
    if (places.size() == primitive.positions.size()) return;
    auto edges = adjacency(primitive);
    std::unordered_map<Edge, std::vector<HalfEdge>, EdgeHash> seams;
    for (const auto& [edge, uses] : edges) {
        if (uses.size() != 1 || place[edge.first] == place[edge.second]) continue;
        seams[edge_key(place[edge.first], place[edge.second])].push_back(uses.front());
    }
    DisjointSets sets(primitive.positions.size());
    for (const auto& [key, pair] : seams) {
        (void)key;
        if (pair.size() != 2 || place[pair[0].from] != place[pair[1].to] ||
            place[pair[0].to] != place[pair[1].from]) continue;
        // Different vertex IDs on opposing edges need evidence of a render
        // split. Two independent parts can have identical boundary positions.
        const bool split = std::ranges::any_of(primitive.attributes, [&](const AttributeStream& stream) {
            return !same_stream(stream, pair[0].from, pair[1].to) ||
                   !same_stream(stream, pair[0].to, pair[1].from);
        });
        if (!split) continue;
        sets.join(pair[0].from, pair[1].to);
        sets.join(pair[0].to, pair[1].from);
    }
    for (auto& corner : primitive.corners) corner.vertex = sets.root(corner.vertex);
}

}
