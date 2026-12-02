#include "diagnostics.hpp"
#include "assetopt/repair.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <map>
#include <set>

namespace assetopt {
namespace {
using Json = nlohmann::json;

Json snapshot(const Primitive& p) {
    const auto a = analyze(p);
    std::map<unsigned, unsigned> incidence;
    std::set<Index> nonmanifold(a.bow_ties.begin(), a.bow_ties.end());
    auto defects = Json::array();
    std::vector<Edge> bad;
    for (const auto& [e, uses] : a.edges) {
        ++incidence[static_cast<unsigned>(uses.size())];
        if (uses.size() > 2) bad.push_back(e);
    }
    std::ranges::sort(bad, [](Edge a, Edge b) { return std::tie(a.first, a.second) < std::tie(b.first, b.second); });
    for (auto e : bad) {
        nonmanifold.insert(e.first);
        nonmanifold.insert(e.second);
        auto faces = Json::array();
        for (auto h : a.edges.at(e)) {
            const auto i = h.face * 3;
            faces.push_back({{"face", h.face},
                             {"corners", {p.corners[i].vertex, p.corners[i + 1].vertex, p.corners[i + 2].vertex}}});
        }
        defects.push_back({{"edge", {e.first, e.second}},
                           {"endpoints", {p.positions[e.first], p.positions[e.second]}},
                           {"incident_faces", std::move(faces)}});
    }
    std::uint64_t hash = 14695981039346656037ull;
    for (auto c : p.corners) {
        hash ^= c.vertex;
        hash *= 1099511628211ull;
    }
    return {{"triangles", a.geometry.triangles},
            {"indices", p.corners.size()},
            {"ordered_index_fnv1a64", hash},
            {"geometric_vertices", a.geometry.topology_vertices},
            {"render_vertices", a.geometry.render_vertices},
            {"edge_incidence_histogram", incidence},
            {"boundary_edges", a.geometry.boundary_edges},
            {"nonmanifold_edges", bad.size()},
            {"nonmanifold_vertices", nonmanifold.size()},
            {"bow_ties", a.bow_ties},
            {"edge_components", a.edge_components},
            {"vertex_components", a.geometry.components},
            {"duplicate_faces", a.equivalent_faces.size()},
            {"coincident_faces", a.coincident_faces},
            {"degenerate_triangles", a.geometry.degenerate_triangles},
            {"uv_seams", a.uv_seam_edges},
            {"normal_discontinuities", a.normal_seam_edges},
            {"material", p.material},
            {"defects", std::move(defects)}};
}

Primitive indexed_buffer(const Primitive& reference, const SimplifierTrace& trace,
                         const std::vector<Index>& indices) {
    Primitive p{trace.normalized_positions, {}, reference.attributes, reference.wedge_count, reference.material};
    for (auto w : indices)
        p.corners.push_back({w, w});
    return p;
}
// Diagnostic ablation on clean position-only inputs. Each component receives a
// proportional face budget and a one-face floor. Final QA still uses the full reference.
Simplification component_probe(const Primitive& ref, std::size_t target, double error, SimplifierTrace& buffers,
                               Json& calls) {
    const auto a = analyze(ref);
    if (!ref.attributes.empty() || a.edge_components > 64)
        throw InputError("component experiment requires <=64 position-only components");
    std::map<Index, std::vector<Corner>> groups;
    for (std::size_t i = 0; i < ref.corners.size(); ++i)
        groups[a.face_component[i / 3]].push_back(ref.corners[i]);
    Simplification pooled{ref, 0, {}, 0, {}};
    pooled.primitive.corners.clear();
    buffers.normalized_positions.resize(ref.wedge_count);
    buffers.explicit_locks.resize(ref.wedge_count);
    for (const auto c : ref.corners)
        buffers.normalized_positions[c.wedge] = ref.positions[c.vertex];
    const double diagonal = a.geometry.bounds.diagonal();
    for (auto& [id, corners] : groups) {
        auto part = ref;
        part.corners = std::move(corners);
        const auto stats = measure(part);
        const auto budget = std::max<std::size_t>(
            1, static_cast<std::size_t>(std::ceil(double(target) * stats.triangles / a.geometry.triangles)));
        SimplifierTrace t;
        const auto r = cpu_backend().simplify(
            part, budget, static_cast<float>(error * diagonal / stats.bounds.diagonal()), {{}, false, false, &t});
        pooled.primitive.corners.insert(pooled.primitive.corners.end(), r.primitive.corners.begin(),
                                        r.primitive.corners.end());
        for (auto c : part.corners)
            buffers.input_indices.push_back(c.wedge);
        for (auto c : r.primitive.corners)
            buffers.output_indices.push_back(c.wedge);
        for (std::size_t i = 0; i < t.explicit_locks.size(); ++i)
            buffers.explicit_locks[i] |= t.explicit_locks[i];
        pooled.locks.total += r.locks.total;
        pooled.estimated_error = std::max(pooled.estimated_error,
                                          static_cast<float>(r.estimated_error * stats.bounds.diagonal() / diagonal));
        calls.push_back({{"component", id},
                         {"before", stats.triangles},
                         {"budget", budget},
                         {"after", r.primitive.corners.size() / 3},
                         {"diagonal", stats.bounds.diagonal()},
                         {"error_in_component_frame", r.estimated_error},
                         {"locks", r.locks.total}});
    }
    return pooled;
}

} // namespace

Json diagnose_reduction(const std::filesystem::path& input, const std::filesystem::path& scratch, double ratio,
                        const std::string& strategy, const QualityLimits& limits) {
    const auto start = std::chrono::steady_clock::now();
    const auto raw = read_glb(input, TopologyView::raw_indices);
    const auto asset = read_glb(input);
    auto candidate = asset.scene;
    auto traces = Json::array();
    for (std::size_t m = 0; m < asset.scene.meshes.size(); ++m) {
        for (std::size_t j = 0; j < asset.scene.meshes[m].primitives.size(); ++j) {
            const auto& source = asset.scene.meshes[m].primitives[j];
            const auto repair = repair_conservatively(source, analyze(source));
            const auto& ref = repair.reference;
            const auto target = static_cast<std::size_t>(std::ceil(ref.corners.size() / 3 * ratio));
            SimplifierTrace buffers;
            std::vector<Index> locks;
            if (strategy == "endpoints" || strategy == "ring") {
                const auto trial = cpu_backend().simplify(ref, target, static_cast<float>(limits.maximum));
                const auto old = edge_incidence(ref);
                std::set<Index> seeds;
                for (const auto& [edge, use] : edge_incidence(trial.primitive)) {
                    const auto found = old.find(edge);
                    if (use.count > 2 && (found == old.end() || use.count > found->second.count)) {
                        seeds.insert(edge.first);
                        seeds.insert(edge.second);
                    }
                }
                auto expanded = seeds;
                if (strategy == "ring")
                    for (const auto& [edge, use] : old) {
                        if (seeds.contains(edge.first) || seeds.contains(edge.second)) {
                            expanded.insert(edge.first);
                            expanded.insert(edge.second);
                        }
                    }
                locks.assign(expanded.begin(), expanded.end());
            }
            auto calls = Json::array();
            auto result = strategy == "components"
                              ? component_probe(ref, target, limits.maximum, buffers, calls)
                              : cpu_backend().simplify(ref, target, static_cast<float>(limits.maximum),
                                                       {locks, strategy == "folds", strategy == "regularize", &buffers,
                                                        strategy == "guarded", strategy == "permissive"});
            if (buffers.input_indices.empty())
                throw InputError("diagnostic requires a simplifiable repaired primitive");
            auto& out = candidate.meshes[m].primitives[j];
            out = std::move(result.primitive);
            auto stages = Json::object();
            stages["01_source_indices"] = snapshot(raw.scene.meshes[m].primitives[j]);
            stages["02_canonical"] = snapshot(source);
            stages["03_repaired"] = snapshot(ref);
            stages["04_meshopt_input"] = snapshot(indexed_buffer(ref, buffers, buffers.input_indices));
            stages["05_meshopt_output"] = snapshot(indexed_buffer(ref, buffers, buffers.output_indices));
            stages["06_candidate"] = snapshot(out);
            const auto a = analyze(ref);
            std::map<Index, std::set<Index>> components;
            for (std::size_t i = 0; i < ref.corners.size(); ++i)
                components[a.face_component[i / 3]].insert(ref.corners[i].wedge);
            auto distribution = Json::array();
            for (const auto& [id, wedges] : components)
                distribution.push_back({{"component", id},
                                        {"wedges", wedges.size()},
                                        {"locked", std::ranges::count_if(wedges, [&](auto w) {
                                             return (buffers.explicit_locks[w] & 1) != 0;
                                         })}});
            const auto q = compare(ref, out, limits);
            std::map<Vec3, Vec3> normalized_to_original;
            std::set<Vec3> source_positions;
            for (const auto corner : ref.corners) {
                normalized_to_original.emplace(buffers.normalized_positions[corner.wedge],
                                               ref.positions[corner.vertex]);
                source_positions.insert(ref.positions[corner.vertex]);
            }
            // Track the render-index defects through corner provenance, including
            // reference geometry IDs and source faces incident to both endpoints.
            auto lineage = Json::array();
            std::vector<Index> wedge_vertex(ref.wedge_count);
            for (auto c : ref.corners)
                wedge_vertex[c.wedge] = c.vertex;
            for (const auto& defect : stages.at("05_meshopt_output").at("defects")) {
                const Index va = wedge_vertex[defect["edge"][0].get<Index>()],
                            vb = wedge_vertex[defect["edge"][1].get<Index>()];
                auto key = Edge{std::min(va, vb), std::max(va, vb)};
                const auto prior = a.edges.find(key);
                std::vector<Index> original_faces;
                if (prior != a.edges.end())
                    for (auto h : prior->second)
                        original_faces.push_back(repair.face_sources[h.face]);
                lineage.push_back({{"meshopt_wedges", defect["edge"]},
                                   {"reference_vertices", {va, vb}},
                                   {"reference_positions", {ref.positions[va], ref.positions[vb]}},
                                   {"source_incident_faces", original_faces},
                                   {"reference_incidence", prior == a.edges.end() ? 0 : prior->second.size()},
                                   {"raw_output_incidence", defect.at("incident_faces").size()}});
            }
            traces.push_back({{"mesh", m},
                              {"primitive", j},
                              {"part_id", "mesh/primitive slot; no additional PartID channel"},
                              {"stages", std::move(stages)},
                              {"output_defect_lineage", std::move(lineage)},
                              {"component_calls", calls},
                              {"distinct_source_positions", source_positions.size()},
                              {"distinct_meshopt_positions", normalized_to_original.size()},
                              {"stage_04_05_frame", strategy == "components"
                                                        ? "pooled reference frame; per-call diagonal supplied"
                                                        : "actual normalized float32 meshoptimizer positions"},
                              {"target", target},
                              {"returned_error", result.estimated_error},
                              {"locked", result.locks.total},
                              {"protected_seam_wedges", std::ranges::count(buffers.explicit_locks,2)},
                              {"additional_locked", result.locks.additional},
                              {"locked_fraction", double(result.locks.total) / a.geometry.render_vertices},
                              {"by_component", distribution},
                              {"mapping", "04/05: stable reference wedges; 06: wedge to reference geometry; 07/08: "
                                          "same corner order, dense GLB indices"},
                              {"repair_face_map_size", repair.face_sources.size()},
                              {"corner_map_size", repair.corner_sources.size()},
                              {"geometry_violations", q.violations},
                              {"p95", q.p95},
                              {"p99", q.p99},
                              {"max", q.maximum},
                              {"normal_p95_deg", q.normal_p95_degrees}});
        }
    }
    const auto file = scratch / "diagnostic.glb";
    write_glb(asset, candidate, file);
    const auto encoded = read_glb(file, TopologyView::raw_indices);
    const auto decoded = read_glb(file);
    for (auto& trace : traces) {
        const auto m = trace.at("mesh").get<std::size_t>(), j = trace.at("primitive").get<std::size_t>();
        trace["stages"]["07_glb_indices"] = snapshot(encoded.scene.meshes[m].primitives[j]);
        trace["stages"]["08_reimported"] = snapshot(decoded.scene.meshes[m].primitives[j]);
        const auto& final = candidate.meshes[m].primitives[j];
        const auto& imported = decoded.scene.meshes[m].primitives[j];
        std::map<Index, Index> to_decoded;
        for (std::size_t i = 0; i < final.corners.size(); ++i)
            to_decoded[final.corners[i].vertex] = imported.corners[i].vertex;
        const auto final_edges = edge_incidence(final), imported_edges = edge_incidence(imported);
        for (auto& d : trace["output_defect_lineage"]) {
            const Index a = d["reference_vertices"][0], b = d["reference_vertices"][1];
            const auto found = final_edges.find({std::min(a, b), std::max(a, b)});
            d["candidate_incidence"] = found == final_edges.end() ? 0u : found->second.count;
            if (to_decoded.contains(a) && to_decoded.contains(b)) {
                const auto x = to_decoded.at(a), y = to_decoded.at(b);
                d["decoded_vertices"] = {x, y};
                const auto edge = imported_edges.find({std::min(x, y), std::max(x, y)});
                d["decoded_incidence"] = edge == imported_edges.end() ? 0u : edge->second.count;
            }
        }
    }
    return {
        {"strategy", strategy},
        {"ratio", ratio},
        {"primitives", traces},
        {"bytes", std::filesystem::file_size(file)},
        {"decoded_identity_bijection", equivalent_geometry(candidate, decoded.scene)},
        {"public_stop_reason", "not exposed by meshoptimizer 1.3"},
        {"duration_ms", std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - start).count()}};
}
} // namespace assetopt
