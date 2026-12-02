#include "assetopt/repair.hpp"

#include <algorithm>
#include <cmath>
#include <numeric>

namespace assetopt {
namespace {

using Segment = std::array<Vec3, 2>;

std::vector<Segment> surface_boundary(const Primitive& p, const MeshAnalysis& analysis) {
    std::vector<bool> ignored(p.corners.size() / 3);
    for (const auto face : analysis.zero_area_faces) ignored[face] = true;
    for (const auto face : analysis.equivalent_faces) ignored[face] = true;
    std::vector<Segment> result;
    for (const auto& [edge, incident] : analysis.edges) {
        const auto count = std::ranges::count_if(incident, [&](auto half) { return !ignored[half.face]; });
        if (count != 1) continue;
        auto a = p.positions[edge.first], b = p.positions[edge.second];
        if (b < a) std::swap(a, b);
        result.push_back({a, b});
    }
    std::ranges::sort(result);
    return result;
}

bool preserves_surface_invariants(const Primitive& old, const MeshAnalysis& before,
                                  const Primitive& candidate, const MeshAnalysis& after) {
    return before.geometry.bounds.min == after.geometry.bounds.min &&
        before.geometry.bounds.max == after.geometry.bounds.max &&
        before.edge_components <= after.edge_components + before.zero_area_faces.size() &&
        after.geometry.nonmanifold_edges <= before.geometry.nonmanifold_edges &&
        after.geometry.inconsistent_winding_edges <= before.geometry.inconsistent_winding_edges &&
        after.geometry.degenerate_triangles <= before.geometry.degenerate_triangles &&
        after.geometry.degenerate_uv_triangles <= before.geometry.degenerate_uv_triangles &&
        candidate.material == old.material &&
        surface_boundary(old, before) == surface_boundary(candidate, after);
}

std::vector<Index> source_indices(const std::vector<Index>& sources, const std::vector<Index>& faces) {
    std::vector<Index> ids;
    ids.reserve(faces.size());
    for (const auto i : faces) ids.push_back(sources[i]);
    std::ranges::sort(ids);
    ids.erase(std::unique(ids.begin(), ids.end()), ids.end());
    return ids;
}

void remove_faces(MeshRepair& result, MeshAnalysis& analysis, std::vector<Index> faces, std::string operation) {
    if (faces.empty()) return;
    auto dirty = result.reference;
    std::vector<bool> removed(dirty.corners.size() / 3);
    for (const auto face : faces) removed[face] = true;
    auto op = RepairAction{std::move(operation), source_indices(result.face_sources, faces), faces.size(), false, {}};
    dirty.corners.clear();
    std::vector<Index> retained, retained_corners;
    for (Index face = 0; face < removed.size(); ++face) {
        if (removed[face]) continue;
        const auto it = result.reference.corners.begin() + face * 3;
        dirty.corners.insert(dirty.corners.end(), it, it + 3);
        retained.push_back(result.face_sources[face]);
        const auto source = result.corner_sources.begin() + face * 3;
        retained_corners.insert(retained_corners.end(), source, source + 3);
    }
    if (!dirty.corners.empty()) {
        auto checked = analyze(dirty);
        if (preserves_surface_invariants(result.reference, analysis, dirty, checked)) {
            result.reference = std::move(dirty);
            result.face_sources = std::move(retained);
            result.corner_sources = std::move(retained_corners);
            analysis = std::move(checked);
            op.applied = true;
        }
    }
    op.reason = op.applied ? "exactly_redundant_surface" : "kept_to_preserve_surface_invariants";
    result.actions.push_back(std::move(op));
}

std::vector<Index> redundant_zero_area(const Primitive& p, const MeshAnalysis& analysis) {
    std::vector<bool> has_surface(p.positions.size());
    for (std::size_t i = 0; i < p.corners.size(); i += 3) {
        if (triangle_double_area(p, i) == 0.0) continue;
        for (std::size_t j = 0; j < 3; ++j) has_surface[p.corners[i + j].vertex] = true;
    }
    std::vector<Index> faces;
    for (const auto face : analysis.zero_area_faces) {
        const auto i = face * 3;
        if (has_surface[p.corners[i].vertex] && has_surface[p.corners[i + 1].vertex] &&
            has_surface[p.corners[i + 2].vertex]) faces.push_back(face);
    }
    return faces;
}

bool shading_confirms_flip(const Primitive& p, Index face) {
    const auto* normals = p.attribute("NORMAL");
    if (!normals) return true;
    const auto i = face * 3;
    const auto& a = p.positions[p.corners[i].vertex];
    const auto& b = p.positions[p.corners[i + 1].vertex];
    const auto& c = p.positions[p.corners[i + 2].vertex];
    const std::array ab{double(b[0]) - a[0], double(b[1]) - a[1], double(b[2]) - a[2]};
    const std::array ac{double(c[0]) - a[0], double(c[1]) - a[1], double(c[2]) - a[2]};
    const std::array n{ab[1] * ac[2] - ab[2] * ac[1], ab[2] * ac[0] - ab[0] * ac[2],
        ab[0] * ac[1] - ab[1] * ac[0]};
    const double length = std::hypot(n[0], n[1], n[2]);
    for (Index j = 0; j < 3; ++j) {
        const auto& shade = normals->values[p.corners[i + j].wedge];
        if (n[0] * shade[0] + n[1] * shade[1] + n[2] * shade[2] >= -0.2 * length) return false;
    }
    return length > 0;
}

void orient(MeshRepair& result, MeshAnalysis& analysis) {
    if (!analysis.geometry.inconsistent_winding_edges) return;
    const auto& source = result.reference;
    const auto count = source.corners.size() / 3;
    std::vector<std::vector<std::pair<Index, bool>>> neighbors(count);
    std::vector<bool> uncertain(count);
    for (const auto& [edge, uses] : analysis.edges) {
        (void)edge;
        if (uses.size() > 2) {
            for (const auto half : uses) uncertain[half.face] = true;
        }
        if (uses.size() != 2 || uses[0].face == uses[1].face) continue;
        const bool flip = uses[0].from == uses[1].from;
        neighbors[uses[0].face].emplace_back(uses[1].face, flip);
        neighbors[uses[1].face].emplace_back(uses[0].face, flip);
    }
    std::vector<int> parity(count, -1);
    std::vector<Index> selected;
    for (Index seed = 0; seed < count; ++seed) {
        if (parity[seed] >= 0) continue;
        std::vector<Index> component{seed};
        parity[seed] = 0;
        bool ambiguous = false;
        std::array<double, 2> areas{};
        for (std::size_t i = 0; i < component.size(); ++i) {
            const auto face = component[i];
            ambiguous |= uncertain[face];
            areas[parity[face]] += triangle_double_area(source, face * 3);
            for (const auto& [to, flip] : neighbors[face]) {
                const int expected = parity[face] ^ flip;
                if (parity[to] < 0) {
                    parity[to] = expected;
                    component.push_back(to);
                } else ambiguous |= parity[to] != expected;
            }
        }
        const int minor = areas[1] <= areas[0] ? 1 : 0;
        if (ambiguous || areas[minor] == 0.0 || areas[minor] > 0.15 * (areas[0] + areas[1])) continue;
        std::vector<Index> flips;
        for (const auto face : component) if (parity[face] == minor) flips.push_back(face);
        if (std::ranges::all_of(flips, [&](Index face) { return shading_confirms_flip(source, face); })) {
            selected.insert(selected.end(), flips.begin(), flips.end());
        }
    }
    auto action = RepairAction{"orient_minority_faces", source_indices(result.face_sources, selected), selected.size(),
        false, "orientation_not_resolved_confidently"};
    if (!selected.empty()) {
        auto candidate = source;
        for (const auto face : selected) std::swap(candidate.corners[face * 3 + 1], candidate.corners[face * 3 + 2]);
        auto checked = analyze(candidate);
        if (preserves_surface_invariants(source, analysis, candidate, checked) &&
            checked.geometry.inconsistent_winding_edges < analysis.geometry.inconsistent_winding_edges) {
            result.reference = std::move(candidate);
            analysis = std::move(checked);
            action.applied = true;
            action.reason = "orientable_component_with_clear_majority";
            for (const auto face : selected) std::swap(result.corner_sources[face * 3 + 1], result.corner_sources[face * 3 + 2]);
        }
    }
    result.actions.push_back(std::move(action));
}

void split_fans(MeshRepair& result, MeshAnalysis& analysis) {
    if (analysis.bow_ties.empty()) return;
    const auto& source = result.reference;
    auto candidate = source;
    std::vector<bool> split(source.positions.size());
    for (const auto vertex : analysis.bow_ties) split[vertex] = true;
    for (const auto& [edge, uses] : analysis.edges) {
        if (uses.size() > 2 || (uses.size() == 2 && uses[0].from == uses[1].from)) {
            split[edge.first] = split[edge.second] = false;
        }
    }
    for (const auto face : analysis.zero_area_faces) {
        for (Index j = 0; j < 3; ++j) split[source.corners[face * 3 + j].vertex] = false;
    }
    std::unordered_map<Index, Index> vertex_by_fan;
    std::unordered_map<Edge, Index, EdgeHash> wedge_by_fan;
    std::vector<bool> first_fan(source.positions.size());
    std::vector<bool> wedge_used(source.wedge_count);
    std::vector<Index> touched;
    for (Index i = 0; i < source.corners.size(); ++i) {
        const auto corner = source.corners[i];
        if (!split[corner.vertex]) continue;
        const auto fan = analysis.corner_fan[i];
        const auto [vertex, inserted] = vertex_by_fan.try_emplace(fan, corner.vertex);
        if (inserted && first_fan[corner.vertex]) {
            vertex->second = static_cast<Index>(candidate.positions.size());
            candidate.positions.push_back(source.positions[corner.vertex]);
        }
        first_fan[corner.vertex] = true;
        const auto [wedge, fresh] = wedge_by_fan.try_emplace(Edge{fan, corner.wedge}, corner.wedge);
        if (fresh && wedge_used[corner.wedge]) {
            wedge->second = static_cast<Index>(candidate.wedge_count++);
            for (std::size_t j = 0; j < source.attributes.size(); ++j) {
                candidate.attributes[j].values.push_back(source.attributes[j].values[corner.wedge]);
            }
        }
        wedge_used[corner.wedge] = true;
        candidate.corners[i] = {vertex->second, wedge->second};
        if (vertex->second != corner.vertex || wedge->second != corner.wedge) touched.push_back(i / 3);
    }
    const auto count = static_cast<std::size_t>(std::ranges::count(first_fan, true));
    auto action = RepairAction{"split_disconnected_vertex_fans", source_indices(result.face_sources, touched),
        count, false, "remaining_fans_need_stronger_evidence"};
    if (count) {
        auto checked = analyze(candidate);
        if (checked.bow_ties.size() < analysis.bow_ties.size() &&
            preserves_surface_invariants(source, analysis, candidate, checked)) {
            result.reference = std::move(candidate);
            analysis = std::move(checked);
            action.applied = true;
            action.reason = "split_changed_connectivity_only";
        }
    }
    result.actions.push_back(std::move(action));
}

using Direction = std::array<double, 3>;

Direction face_normal(const Vec3& a, const Vec3& b, const Vec3& c) {
    const Direction ab{double(b[0]) - a[0], double(b[1]) - a[1], double(b[2]) - a[2]};
    const Direction ac{double(c[0]) - a[0], double(c[1]) - a[1], double(c[2]) - a[2]};
    return {ab[1] * ac[2] - ab[2] * ac[1], ab[2] * ac[0] - ab[0] * ac[2], ab[0] * ac[1] - ab[1] * ac[0]};
}

double norm(const Direction& n) { return std::hypot(n[0], n[1], n[2]); }

double dot(const Direction& a, const Direction& b) {
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}

bool boundary_neighbor(const MeshAnalysis& a, const std::array<Index, 3>& loop,
                       std::array<HalfEdge, 3>& neighbors) {
    for (std::size_t j = 0; j < 3; ++j) {
        const auto from = loop[j], to = loop[(j + 1) % 3];
        const auto found = a.edges.find({std::min(from, to), std::max(from, to)});
        if (found == a.edges.end() || found->second.size() != 1 || found->second[0].from != to) return false;
        neighbors[j] = found->second.front();
    }
    return neighbors[0].face != neighbors[1].face && neighbors[0].face != neighbors[2].face &&
        neighbors[1].face != neighbors[2].face;
}

bool fill_verified_gap(MeshRepair& result, MeshAnalysis& analysis, std::array<Index, 3> loop) {
    const auto& p = result.reference;
    auto key = loop;
    std::ranges::sort(key);
    if (key[0] == key[1] || key[1] == key[2] || key[2] >= p.positions.size()) return false;
    const auto where = std::ranges::find_if(analysis.boundaries, [&](const BoundaryRegion& boundary) {
        return boundary.loop && std::ranges::equal(boundary.vertices, key);
    });
    if (where == analysis.boundaries.end() || where->perimeter > 0.04 * analysis.geometry.bounds.diagonal()) return false;
    std::array<HalfEdge, 3> neighbor{};
    if (!boundary_neighbor(analysis, loop, neighbor)) {
        std::swap(loop[1], loop[2]);
        if (!boundary_neighbor(analysis, loop, neighbor)) return false;
    }
    const auto n = face_normal(p.positions[loop[0]], p.positions[loop[1]], p.positions[loop[2]]);
    if (norm(n) <= analysis.geometry.bounds.diagonal() * analysis.geometry.bounds.diagonal() * 1e-14) return false;
    std::array<Index, 3> corners{}, source_faces{};
    for (std::size_t i = 0; i < 3; ++i) {
        const auto& adjacent = neighbor[i];
        const auto orig = adjacent.face * 3;
        const auto adjacent_normal = face_normal(p.positions[p.corners[orig].vertex],
            p.positions[p.corners[orig + 1].vertex], p.positions[p.corners[orig + 2].vertex]);
        if (dot(n, adjacent_normal) < 0.985 * norm(n) * norm(adjacent_normal) || norm(adjacent_normal) == 0) return false;
        const auto corner = orig + (adjacent.corner + 1) % 3;
        const auto& previous = neighbor[(i + 2) % 3];
        const auto previous_corner = previous.face * 3 + previous.corner;
        if (!std::ranges::all_of(p.attributes, [&](const AttributeStream& attr) {
                return attr.values[p.corners[corner].wedge] == attr.values[p.corners[previous_corner].wedge];
            })) return false;
        corners[i] = corner;
        source_faces[i] = adjacent.face;
    }
    // Reject any unrelated triangle touching the proposed patch bounds.
    Bounds patch;
    for (const auto vertex : loop) {
        const auto& v = p.positions[vertex];
        patch.add({v[0], v[1], v[2]});
    }
    for (std::size_t i = 0; i < p.corners.size(); i += 3) {
        Bounds triangle;
        bool incident = false;
        for (std::size_t j = 0; j < 3; ++j) {
            const auto vertex = p.corners[i + j].vertex;
            incident |= std::ranges::find(loop, vertex) != loop.end();
            const auto& v = p.positions[vertex];
            triangle.add({v[0], v[1], v[2]});
        }
        if (incident) continue;
        bool separated = false;
        for (std::size_t j = 0; j < 3; ++j) {
            separated |= triangle.max[j] < patch.min[j] || patch.max[j] < triangle.min[j];
        }
        if (!separated) return false;
    }
    auto candidate = p;
    for (const auto corner : corners) candidate.corners.push_back(p.corners[corner]);
    auto checked = analyze(candidate);
    const auto& before = analysis.geometry;
    const auto& after = checked.geometry;
    if (after.boundary_edges + 3 != before.boundary_edges || after.components != before.components ||
        checked.edge_components != analysis.edge_components || checked.bow_ties.size() > analysis.bow_ties.size() ||
        after.degenerate_triangles != before.degenerate_triangles || after.degenerate_uv_triangles != before.degenerate_uv_triangles ||
        after.inconsistent_winding_edges != before.inconsistent_winding_edges ||
        after.nonmanifold_edges != before.nonmanifold_edges || checked.coincident_faces != analysis.coincident_faces) {
        return false;
    }
    auto provenance = source_indices(result.face_sources, {source_faces[0], source_faces[1], source_faces[2]});
    for (const auto corner : corners) {
        const auto source = result.corner_sources[corner];
        result.corner_sources.push_back(source);
    }
    result.face_sources.push_back(generated_face);
    result.reference = std::move(candidate);
    analysis = std::move(checked);
    result.actions.push_back({"fill_verified_triangle_gap", std::move(provenance), 1, true,
        "independent_provenance_and_single_small_locally_coplanar_loop"});
    return true;
}

void compact(MeshRepair& repair, const MeshAnalysis& analysis) {
    const auto& p = repair.reference;
    Primitive compacted;
    compacted.material = p.material;
    for (const auto& stream : p.attributes) compacted.attributes.push_back({stream.semantic, stream.width, {}, stream.uv_error_scale});
    constexpr Index unmapped = std::numeric_limits<Index>::max();
    std::vector<Index> vertices(p.positions.size(), unmapped), wedges(p.wedge_count, unmapped);
    const auto welded = analysis.equivalent_render_wedges;
    std::vector<Index> touched;
    for (Index i = 0; i < p.corners.size(); ++i) {
        const auto c = p.corners[i];
        auto& v = vertices[c.vertex];
        if (v == unmapped) {
            v = static_cast<Index>(compacted.positions.size());
            compacted.positions.push_back(p.positions[c.vertex]);
        }
        const auto representative = analysis.wedge_representative[c.wedge];
        auto& w = wedges[representative];
        if (w == unmapped) {
            w = static_cast<Index>(compacted.wedge_count++);
            for (std::size_t j = 0; j < p.attributes.size(); ++j) {
                compacted.attributes[j].values.push_back(p.attributes[j].values[representative]);
            }
        }
        if (representative != c.wedge) touched.push_back(i / 3);
        compacted.corners.push_back({v, w});
    }
    const auto unused = p.positions.size() - compacted.positions.size() +
        p.wedge_count - compacted.wedge_count - welded;
    const auto checked = analyze(compacted);
    if (!preserves_surface_invariants(p, analysis, compacted, checked) ||
        checked.bow_ties.size() != analysis.bow_ties.size()) {
        if (unused || welded) repair.actions.push_back({"compact_unused_and_weld", {}, unused + welded,
            false, "kept_to_preserve_surface_invariants"});
        return;
    }
    if (welded) repair.actions.push_back({"weld_equivalent_render_wedges", source_indices(repair.face_sources, touched),
        welded, true, "exact_attributes_and_same_vertex_fan"});
    if (unused) repair.actions.push_back({"remove_unused_positions_and_wedges", {}, unused, true, "unreferenced_buffers"});
    repair.reference = std::move(compacted);
}

}

MeshRepair repair_conservatively(const Primitive& source, const MeshAnalysis& diagnosed,
                                std::span<const VerifiedTriangleGap> verified_gaps) {
    MeshRepair result{source, std::vector<Index>(source.corners.size() / 3),
        std::vector<Index>(source.corners.size()), {}};
    std::iota(result.face_sources.begin(), result.face_sources.end(), Index{0});
    std::iota(result.corner_sources.begin(), result.corner_sources.end(), Index{0});
    auto analysis = diagnosed;
    remove_faces(result, analysis, analysis.equivalent_faces, "remove_equivalent_triangles");
    remove_faces(result, analysis, redundant_zero_area(result.reference, analysis), "remove_redundant_zero_area_triangles");
    orient(result, analysis);
    split_fans(result, analysis);
    for (const auto& gap : verified_gaps) {
        if (!fill_verified_gap(result, analysis, gap.vertices)) {
            result.actions.push_back({"fill_verified_triangle_gap", {}, 1, false,
                "gap_failed_size_adjacency_attribute_or_overlap_checks"});
        }
    }
    compact(result, analysis);
    if (!analysis.boundaries.empty()) {
        result.actions.push_back({"fill_holes_or_bridge_cracks", {}, analysis.boundaries.size(), false,
            "no_independent_evidence_of_accidental_opening"});
    }
    return result;
}

}
