#include "assetopt/application.hpp"
#include "diagnostics.hpp"
#include "visual.hpp"
#include "content_identity.hpp"

#include <map>
#include <set>

#include "assetopt/backend.hpp"
#include "assetopt/build_info.hpp"
#include "assetopt/glb.hpp"
#include "assetopt/intersections.hpp"
#include "assetopt/protection.hpp"
#include "assetopt/quality.hpp"
#include "assetopt/repair.hpp"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <csignal>
#include <fstream>
#include <iostream>
#include <iterator>
#include <optional>
#include <thread>
#include <unordered_map>

#ifdef __APPLE__
#include <sys/resource.h>
#endif

namespace assetopt {
namespace {

namespace fs = std::filesystem;
using Json = nlohmann::json;
using Clock = std::chrono::steady_clock;

volatile std::sig_atomic_t interrupted = 0;
void on_interrupt(int) { interrupted = 1; }

struct ResourceLimit : std::runtime_error {
    using std::runtime_error::runtime_error;
};

class Cancelled : public std::runtime_error {
public:
    Cancelled() : std::runtime_error("operation cancelled") {}
};

void check_cancel(const fs::path& marker) {
    if (interrupted || (!marker.empty() && fs::exists(marker))) throw Cancelled();
}

fs::path path_from_utf8(const std::string& path) {
    return fs::path(std::u8string(path.begin(), path.end()));
}

class Transaction {
public:
    explicit Transaction(const fs::path& output) : output_(fs::absolute(output)) {
        if (output_.filename().empty() || output_.filename() == "." || output_.filename() == ".." ||
            !fs::is_directory(output_.parent_path())) throw InputError("output requires an existing parent directory");
        lock_ = output_;
        lock_ += ".assetopt-staging";
        if (fs::symlink_status(output_).type() != fs::file_type::not_found || !fs::create_directory(lock_)) {
            throw InputError("output already exists or is reserved by another job");
        }
    }
    Transaction(const Transaction&) = delete;
    Transaction& operator=(const Transaction&) = delete;

    ~Transaction() {
        std::error_code error;
        fs::remove_all(lock_, error);
    }

    fs::path staging() const { return lock_; }

    void publish(const fs::path& staged) const {
        if (fs::symlink_status(output_).type() != fs::file_type::not_found) {
            throw std::runtime_error("output appeared during processing");
        }
        fs::rename(staged, output_);
    }
private:
    fs::path output_;
    fs::path lock_;
};

struct Arguments {
    std::vector<std::string> positional;
    std::unordered_map<std::string, std::string> options;

    std::string get(const std::string& key, const std::string& fallback = {}) const {
        const auto found = options.find(key);
        return found == options.end() ? fallback : found->second;
    }

    void allow(std::initializer_list<std::string_view> allowed) const {
        for (const auto& [name, value] : options) {
            (void)value;
            if (std::ranges::find(allowed, name) == allowed.end()) throw InputError("unknown option: " + name);
        }
    }
};

Arguments parse(const std::vector<std::string>& args) {
    Arguments result;
    bool end_options = false;
    for (std::size_t i = 1; i < args.size(); ++i) {
        const auto& token = args[i];
        if (token == "--" && !end_options) {
            end_options = true;
        } else if (token.starts_with("--") && !end_options) {
            if (token == "--json") {
                if (!result.options.emplace(token, "true").second) throw InputError("duplicate option: " + token);
                continue;
            }
            if (i + 1 >= args.size() || args[i + 1].starts_with("--") ||
                !result.options.emplace(token, args[i + 1]).second) {
                throw InputError("duplicate option or missing value: " + token);
            }
            ++i;
        } else {
            result.positional.push_back(token);
        }
    }
    return result;
}

void emit(const Json& value) {
    std::cout << value.dump(-1, ' ', false, Json::error_handler_t::replace) << std::endl;
}

class Events {
public:
    void enable(std::string id) { id_ = std::move(id); }

    void send(const char* event, Json fields = Json::object()) {
        if (!id_) return;
        fields["schema_version"] = "2.0";
        fields["seq"] = ++seq_;
        fields["job_id"] = *id_;
        fields["event"] = event;
        emit(fields);
    }

    bool enabled() const { return id_.has_value(); }
private:
    std::optional<std::string> id_;
    unsigned seq_{};
};

void write_json(const fs::path& path, const Json& json) {
    std::ofstream file(path, std::ios::binary | std::ios::trunc);
    file << json.dump(2) << '\n';
    file.close();
    if (!file) throw std::runtime_error("could not write JSON");
}

Json read_json(const fs::path& path) {
    if (fs::file_size(path) > 4 * 1024 * 1024) throw InputError("manifest exceeds prototype size limit");
    std::ifstream file(path, std::ios::binary);
    try {
        return Json::parse(file);
    } catch (const Json::exception& error) {
        throw InputError(std::string("invalid manifest: ") + error.what());
    }
}

Json environment() {
#if defined(__aarch64__) || defined(_M_ARM64)
    const char* arch = "arm64";
#elif defined(__x86_64__) || defined(_M_X64)
    const char* arch = "x86_64";
#else
    const char* arch = "unknown";
#endif
    return {{"sdk_version", AO_VERSION}, {"os", AO_SYSTEM}, {"architecture", arch},
            {"build", AO_BUILD_TYPE}, {"compiler", AO_COMPILER}, {"deployment_target", AO_DEPLOYMENT_TARGET},
            {"logical_threads", std::thread::hardware_concurrency()},
            {"dependencies", {{"vcpkg_baseline", AO_VCPKG_BASELINE}, {"cgltf", AO_CGLTF_VERSION},
                {"meshoptimizer", AO_MESHOPT_VERSION}, {"nlohmann-json", AO_JSON_VERSION}}}};
}

Json resources() {
#ifdef __APPLE__
    rusage usage{};
    if (getrusage(RUSAGE_SELF, &usage) == 0) {
        return {{"peak_rss_bytes", usage.ru_maxrss}, {"method", "getrusage/RUSAGE_SELF; process peak RSS"}};
    }
#endif
    return {{"peak_rss_bytes", nullptr}, {"reason", "process peak RSS unavailable on this build"}};
}

IntersectionAnalysis measured_intersections(const SceneAsset& scene, const SceneAsset* ref,
        const IntersectionAnalysis* baseline, const FaceOrigins* origins, const std::function<void()>& checkpoint) {
    auto analysis = intersections(scene, ref, baseline, origins, checkpoint);
    analysis.report["process_memory"] = resources();
    return analysis;
}

Json bounds_json(const Bounds& bounds) {
    return {{"min", bounds.min}, {"max", bounds.max}, {"diagonal", bounds.diagonal()}};
}

Json stats_json(const SceneStats& stats) {
    const auto& g = stats.geometry;
    return {{"triangles", g.triangles}, {"render_vertices", g.render_vertices},
            {"topology_vertices", g.topology_vertices}, {"components", g.components},
            {"boundary_edges", g.boundary_edges}, {"nonmanifold_edges", g.nonmanifold_edges},
            {"inconsistent_winding_edges", g.inconsistent_winding_edges},
            {"degenerate_triangles", g.degenerate_triangles}, {"degenerate_uv_triangles", g.degenerate_uv_triangles},
            {"mesh_count", stats.meshes}, {"primitive_count", stats.primitives},
            {"instances", stats.instances}, {"materials", stats.materials}, {"textures", stats.textures},
            {"embedded_image_bytes", stats.image_bytes}, {"world_bounds_m", bounds_json(stats.world_bounds)}};
}

Json pivots_json(const SceneAsset& scene) {
    auto pivots = Json::array();
    for (const auto& instance : scene.instances) {
        const auto& m = instance.world;
        pivots.push_back({{"node", instance.node}, {"mesh", instance.mesh},
                         {"world_pivot_m", {m[12], m[13], m[14]}}, {"local_matrix_column_major", instance.local}});
    }
    return pivots;
}

Json metrics_json(const QualityMetrics& metrics, const QualityLimits& limits) {
    return {{"samples", metrics.samples}, {"surface_p95_over_diagonal", metrics.samples ? Json(metrics.p95) : Json()},
            {"surface_p99_over_diagonal", metrics.samples ? Json(metrics.p99) : Json()},
            {"directional_p95_over_diagonal", metrics.samples ? Json(metrics.directional_p95) : Json()},
            {"sampled_max_over_diagonal", metrics.samples ? Json(metrics.maximum) : Json()},
            {"rms_over_diagonal", metrics.samples ? Json(metrics.rms) : Json()},
            {"local_bounds_delta_over_diagonal", metrics.samples ? Json(metrics.bounds_delta) : Json()},
            {"uv_p95", metrics.has_uv ? Json(metrics.uv_p95) : Json()},
            {"normal_p95_degrees", metrics.has_normals ? Json(metrics.normal_p95_degrees) : Json()},
            {"limits", {{"surface_p95_over_diagonal", limits.p95}, {"sampled_max_over_diagonal", limits.maximum},
                        {"uv_p95", limits.uv_p95}, {"normal_p95_degrees", limits.normal_p95_degrees}}},
            {"violations", metrics.violations}};
}

double milliseconds(Clock::time_point start) {
    return std::chrono::duration<double, std::milli>(Clock::now() - start).count();
}

struct Level {
    double ratio;
    QualityLimits limits;
};

constexpr std::array levels{
    Level{0.40, {0.0005, 0.002}}, Level{0.25, {0.001, 0.005}},
    Level{0.12, {0.003, 0.012}}, Level{0.05, {0.008, 0.030}},
};

std::size_t target_for(std::size_t triangles, double ratio) {
    return std::max(std::size_t{1}, static_cast<std::size_t>(std::ceil(triangles * ratio)));
}

bool same_primitive_layout(const SceneAsset& a, const SceneAsset& b) {
    if (a.meshes.size() != b.meshes.size()) return false;
    for (std::size_t i = 0; i < a.meshes.size(); ++i) {
        if (a.meshes[i].primitives.size() != b.meshes[i].primitives.size()) return false;
    }
    return true;
}

double world_bounds_delta(const Bounds& a, const Bounds& b) {
    double distance = 0;
    const auto diagonal = a.diagonal();
    if (diagonal == 0) return a.min == b.min && a.max == b.max ? 0 : std::numeric_limits<double>::infinity();
    for (std::size_t i = 0; i < 3; ++i) {
        distance = std::max({distance, std::abs(a.min[i] - b.min[i]) / diagonal,
                             std::abs(a.max[i] - b.max[i]) / diagonal});
    }
    return distance;
}

struct ProtectedFaces {
    Primitive safe;
    std::vector<Corner> frozen;
};

ProtectedFaces partition_faces(const Primitive& input, const PrimitiveStats& before) {
    ProtectedFaces parts{input, {}};
    if (!before.degenerate_triangles && !before.nonmanifold_edges && !before.inconsistent_winding_edges) return parts;

    std::vector<bool> protected_vertices(input.positions.size());
    for (const auto& [edge, use] : edge_incidence(input)) {
        if (use.count > 2 || (use.count == 2 && use.orientation != 0)) {
            protected_vertices[edge.first] = true;
            protected_vertices[edge.second] = true;
        }
    }
    const double diagonal = before.bounds.diagonal();
    for (std::size_t i = 0; i < input.corners.size(); i += 3) {
        if (triangle_double_area(input, i) > diagonal * diagonal * 1e-14) continue;
        for (std::size_t j = 0; j < 3; ++j) protected_vertices[input.corners[i + j].vertex] = true;
    }
    parts.safe.corners.clear();
    for (std::size_t i = 0; i < input.corners.size(); i += 3) {
        const auto begin = input.corners.begin() + i;
        const bool frozen = std::any_of(begin, begin + 3, [&](const auto corner) {
            return protected_vertices[corner.vertex];
        });
        auto& destination = frozen ? parts.frozen : parts.safe.corners;
        destination.insert(destination.end(), begin, begin + 3);
    }
    return parts;
}

Json analysis_json(const Primitive& p, const MeshAnalysis& data, std::size_t mesh, std::size_t primitive) {
    auto boundaries = Json::array();
    std::array<std::size_t, 3> types{};
    for (const auto& region : data.boundaries) {
        ++types[region.loop ? 0 : region.branched ? 2 : 1];
        if (boundaries.size() >= 128) continue;
        boundaries.push_back({{"vertices", region.vertices.size()}, {"edges", region.edge_count},
            {"perimeter_over_diagonal", data.geometry.bounds.diagonal() > 0
                ? Json(region.perimeter / data.geometry.bounds.diagonal()) : Json()},
            {"type", region.loop ? "loop" : region.branched ? "branched" : "chain"},
            {"classification", "protected_unclassified_opening"}});
    }
    auto streams = Json::array();
    for (const auto& attr : p.attributes) streams.push_back(attr.semantic);
    const auto& g = data.geometry;
    return {{"mesh", mesh}, {"primitive", primitive}, {"material", p.material}, {"attribute_streams", streams},
        {"triangles", g.triangles}, {"topology_vertices", g.topology_vertices}, {"render_vertices", g.render_vertices},
        {"unused_topology_entries", p.positions.size() - g.topology_vertices},
        {"unused_render_vertices", p.wedge_count - g.render_vertices},
        {"excess_render_vertices_at_shared_positions", g.render_vertices - g.topology_vertices},
        {"equivalent_render_wedges", data.equivalent_render_wedges},
        {"vertex_components", g.components}, {"edge_components", data.edge_components},
        {"suspicious_small_islands_preserved", data.suspicious_islands},
        {"boundary_edges", g.boundary_edges}, {"boundary_loops", types[0]}, {"boundary_chains", types[1]},
        {"branched_boundaries", types[2]}, {"boundary_regions", std::move(boundaries)},
        {"nonmanifold_edges", g.nonmanifold_edges}, {"bow_tie_vertices", data.bow_ties.size()},
        {"winding_conflicts", g.inconsistent_winding_edges}, {"coincident_faces", data.coincident_faces},
        {"equivalent_duplicate_faces", data.equivalent_faces.size()}, {"exact_zero_area_faces", data.zero_area_faces.size()},
        {"degenerate_faces", g.degenerate_triangles}, {"degenerate_uv_faces", g.degenerate_uv_triangles},
        {"uv_seam_edges", data.uv_seam_edges}, {"normal_seam_edges", data.normal_seam_edges},
        {"attribute_seam_edges", data.seam_edges}, {"short_edges", data.short_edges},
        {"sliver_faces", data.sliver_faces}, {"minimum_triangle_shape", data.minimum_shape},
        {"spatial_tolerance_local", data.spatial_tolerance}, {"near_or_coincident_vertex_pairs", data.close_vertex_pairs},
        {"spatial_search_truncated", data.spatial_budget_hit},
        {"protected_vertices", std::ranges::count(data.protected_vertices, true)}};
}

Json analyze_scene(const SceneAsset& scene) {
    auto report = Json::array();
    for (std::size_t mesh = 0; mesh < scene.meshes.size(); ++mesh) {
        const auto& primitives = scene.meshes[mesh].primitives;
        for (std::size_t p = 0; p < primitives.size(); ++p) {
            report.push_back(analysis_json(primitives[p], analyze(primitives[p]), mesh, p));
        }
    }
    return report;
}

struct RepairJob {
    SceneAsset scene;
    Json before = Json::array();
    Json after = Json::array();
    Json actions = Json::array();
    Json mapping = Json::array();
    FaceOrigins origins{};
    Json mask = Json::array();
    bool has_remaining_defects{};
    bool has_source_defects{};
};

bool has_fallback_defects(const MeshAnalysis& a) {
    return a.geometry.degenerate_triangles || a.geometry.degenerate_uv_triangles ||
           a.geometry.nonmanifold_edges || a.geometry.inconsistent_winding_edges ||
           !a.bow_ties.empty() || a.coincident_faces;
}

RepairJob repair_scene(const SceneAsset& scene, const fs::path& cancel) {
    RepairJob result{scene};
    for (std::size_t i = 0; i < scene.meshes.size(); ++i) {
        result.origins.emplace_back();
        const auto& source = scene.meshes[i].primitives;
        for (std::size_t j = 0; j < source.size(); ++j) {
            check_cancel(cancel);
            const auto diagnosed = analyze(source[j]);
            result.before.push_back(analysis_json(source[j], diagnosed, i, j));
            auto changed = repair_conservatively(source[j], diagnosed);
            const auto checked = analyze(changed.reference);
            result.after.push_back(analysis_json(changed.reference, checked, i, j));
            result.has_source_defects |= has_fallback_defects(diagnosed);
            result.has_remaining_defects |= has_fallback_defects(checked);
            result.origins.back().push_back(changed.face_sources);
            auto face_map = Json::array();
            for (const auto face : changed.face_sources) {
                face_map.push_back(face == generated_face ? Json() : Json(face));
            }
            result.mapping.push_back({{"mesh", i}, {"primitive", j},
                {"repaired_face_to_source_face", std::move(face_map)},
                {"repaired_corner_to_source_corner", std::move(changed.corner_sources)}});
            auto actions = Json::array();
            auto mask = Json::array();
            for (const auto& edit : changed.actions) {
                actions.push_back({{"operation", edit.operation}, {"count", edit.count},
                    {"applied", edit.applied}, {"reason", edit.reason}});
                if (edit.applied && !edit.source_faces.empty()) {
                    mask.push_back({{"operation", edit.operation}, {"affected_source_faces", edit.source_faces}});
                }
            }
            result.actions.push_back({{"mesh", i}, {"primitive", j}, {"operations", std::move(actions)}});
            result.mask.push_back({{"mesh", i}, {"primitive", j}, {"changed_faces", std::move(mask)}});
            result.scene.meshes[i].primitives[j] = std::move(changed.reference);
        }
    }
    return result;
}

Json locks_json(const SimplificationLocks& locks) {
    return {{"locked_render_vertices", locks.total}, {"boundary", locks.boundary}, {"bounds_extrema", locks.extrema},
        {"attribute_or_topology_split", locks.render_splits}, {"adaptive_topology", locks.additional}};
}

Json replay_json(const ReplayCounters &r) {
    return {{"proposed", r.proposed},
            {"accepted", r.accepted},
            {"reconsidered", r.reconsidered},
            {"obsolete", r.obsolete},
            {"link", r.link},
            {"nonmanifold_edge_incidence", r.nonmanifold},
            {"valence_limit", r.valence},
            {"protection", r.protection},
            {"provenance", r.provenance},
            {"inversion", r.inversion},
            {"degenerate", r.degenerate},
            {"plane", r.plane},
            {"intersection", r.intersections},
            {"uncertain", r.uncertain},
            {"spatial_queries", r.queries},
            {"narrow_tests", r.tests},
            {"index_slot_updates", r.updates},
            {"index_build_ms", r.build_ms},
            {"broad_query_ms", r.query_ms},
            {"narrow_ms", r.narrow_ms},
            {"refit_ms", r.update_ms},
            {"replay_ms", r.total_ms},
            {"index_peak_array_bytes", r.index_bytes},
            {"stop_reason", r.stop}};
}

Json witness_patch(const SceneAsset &scene, const Json &representatives) {
    Json examples = Json::array();
    for (const auto &row : representatives) {
        if (row.at("origin") == "inherited" || row.at("origin") == "source")
            continue;
        Json faces = Json::array();
        for (const auto &addr : row.at("id").get<FacePair>()) {
            const auto &p = scene.meshes.at(addr[1]).primitives.at(addr[2]);
            Json corners = Json::array();
            for (int k = 0; k < 3; ++k) {
                const auto c = p.corners.at(3 * addr[3] + k);
                Json values = Json::object();
                for (const auto &attr : p.attributes)
                    values[attr.semantic] = attr.values[c.wedge];
                corners.push_back({{"vertex", c.vertex},
                                   {"wedge", c.wedge},
                                   {"local_position", p.positions[c.vertex]},
                                   {"attributes", std::move(values)}});
            }
            const auto it = std::ranges::find(scene.instances, addr[0], &Instance::node);
            faces.push_back({{"address", addr},
                             {"material", p.material},
                             {"world_matrix", it->world},
                             {"corners", std::move(corners)}});
        }
        examples.push_back({{"type", row.at("type")},
                            {"policy", row.at("policy")},
                            {"origin", row.at("origin")},
                            {"faces", std::move(faces)}});
        if (examples.size() == 3)
            break;
    }
    return examples;
}

struct LevelCandidate {
    std::vector<Index> origins{}; // exact slots for the single-primitive replay class
    SceneAsset scene;
    Json primitives = Json::array();
    std::size_t target{};
};

constexpr double min_inter_lod_reduction = 0.05;

constexpr bool distinct_lod(std::size_t previous, std::size_t current) {
    // Round the required saving up to the next whole triangle.
    return current < previous && previous - current >= previous / 20 + (previous % 20 != 0);
}
static_assert(!distinct_lod(100, 101) && !distinct_lod(100, 100) && !distinct_lod(100, 96));
static_assert(distinct_lod(100, 95) && !distinct_lod(101, 96));

struct TriedPlans {
    std::map<std::pair<std::size_t,std::size_t>,unsigned> attempts;
    std::set<std::tuple<std::size_t, std::size_t, std::size_t, bool>> keys;
};

LevelCandidate build_level(const SceneAsset &source, const Level &settings, const SimplificationBackend &backend,
                           TriedPlans &tried, const std::function<void()> &checkpoint, const ReplayOptions *replay,
                           bool force_replay, const SceneAsset &reference) {
    LevelCandidate level;
    level.scene = source;
    for (std::size_t i = 0; i < source.meshes.size(); ++i) {
        for (std::size_t j = 0; j < source.meshes[i].primitives.size(); ++j) {
            const auto& primitive = source.meshes[i].primitives[j];
            const auto source_faces = primitive.corners.size() / 3;
            const auto &authority = reference.meshes[i].primitives[j];
            const auto target = target_for(authority.corners.size() / 3, settings.ratio);
            level.target += target;
            auto log = Json::array();
            const auto diagnosed = analyze(primitive);
            const auto partition = partition_faces(primitive, diagnosed.geometry);
            const auto frozen = partition.frozen.size() / 3;
            bool accepted = false;
            std::string reason = target>=source_faces?"target_not_below_working_surface":"no_geometry_candidate";
            const auto try_plan = [&](std::size_t budget, bool guarded) {
                if (partition.safe.corners.empty() || budget >= source_faces || tried.attempts[{i,j}]>=12 ||
                    !tried.keys.emplace(i, j, budget, guarded).second)
                    return false;
                checkpoint();
                const auto start = Clock::now();
                ++tried.attempts[{i,j}];
                const auto safe_target = budget > frozen ? budget - frozen : 1;
                auto candidate =
                    backend.simplify(partition.safe, safe_target, static_cast<float>(settings.limits.maximum),
                                     {{}, false, false, nullptr, guarded, false, guarded ? replay : nullptr});
                candidate.primitive.corners.insert(candidate.primitive.corners.end(), partition.frozen.begin(),
                                                   partition.frozen.end());
                const auto count = candidate.primitive.corners.size() / 3;
                auto locks = locks_json(candidate.locks);
                locks["fraction_of_used_wedges"] = double(candidate.locks.total) / diagnosed.geometry.render_vertices;
                std::map<Index, std::set<Index>> components;
                for (std::size_t k = 0; k < primitive.corners.size(); ++k) {
                    components[diagnosed.face_component[k / 3]].insert(primitive.corners[k].wedge);
                }
                locks["by_component"] = Json::array();
                for (const auto& [id, wedges] : components) {
                    const auto locked = std::ranges::count_if(wedges, [&](auto w) {
                        return w < candidate.locked_wedges.size() && candidate.locked_wedges[w];
                    });
                    locks["by_component"].push_back(
                        {{"component", id}, {"wedges", wedges.size()}, {"explicit_locked", locked}});
                }
                const auto qa_start = Clock::now();
                auto quality = compare(authority, candidate.primitive, settings.limits);
                const auto topology = analyze(candidate.primitive);
                if (topology.bow_ties.size() > diagnosed.bow_ties.size())
                    quality.violations.emplace_back("disconnected_vertex_fans_added");
                if (topology.edge_components != diagnosed.edge_components)
                    quality.violations.emplace_back("edge_connected_component_count_changed");
                if (topology.coincident_faces > diagnosed.coincident_faces)
                    quality.violations.emplace_back("coincident_faces_added");
                // Candidate and reference use the same vertex IDs before export.
                // Catch a new defect even if a different old defect disappeared.
                unsigned new_edges = 0;
                for (const auto& [edge, uses] : topology.edges) {
                    if (uses.size() <= 2) continue;
                    const auto old = diagnosed.edges.find(edge);
                    if (old == diagnosed.edges.end() || uses.size() > old->second.size()) ++new_edges;
                }
                if (new_edges && topology.geometry.nonmanifold_edges <= diagnosed.geometry.nonmanifold_edges) {
                    quality.violations.emplace_back("new_nonmanifold_edge_identity");
                }
                accepted = count < source_faces && quality.violations.empty();
                reason = accepted ? "passed_geometry" : count >= source_faces ? "no_reduction" : "geometry_rejected";
                log.push_back(
                    {{"target_triangles", budget},
                     {"triangles", count},
                     {"status", accepted ? "accepted" : "rejected"},
                     {"selection_reason", guarded ? "bounded_endpoint_replay" : "attribute_aware_proposal"},
                     {"strategy", guarded ? "guarded_link_replay" : "attribute_default"},
                     {"locks", std::move(locks)},
                     {"guarded_collapses", candidate.guarded_collapses},
                     {"replay", replay_json(candidate.replay)},
                     {"geometry_qa_ms", milliseconds(qa_start)},
                     {"new_nonmanifold_edges", new_edges},
                     {"nonmanifold_edges", topology.geometry.nonmanifold_edges},
                     {"bow_ties", topology.bow_ties.size()},
                     {"meshoptimizer_estimate_over_diagonal", candidate.estimated_error},
                     {"stop_reason", "not_exposed_by_meshoptimizer"},
                     {"quality", metrics_json(quality, settings.limits)},
                     {"duration_ms", milliseconds(start)}});
                if (accepted) {
                    if (replay && guarded)
                        level.origins = std::move(candidate.face_origins);
                    level.scene.meshes[i].primitives[j] = std::move(candidate.primitive);
                }
                return accepted;
            };
            // At most three plans in this pass. Only position-only surfaces can
            // replay the proposal without introducing a corner-attribute transfer.
            if (force_replay)
                try_plan(target, true);
            else if (!try_plan(target, false) && !partition.safe.corners.empty()) {
                if (primitive.attributes.empty() && !log.empty() && log.back()["status"] == "rejected")
                    try_plan(target, true);
                if (!accepted) try_plan(target_for(source_faces, (1 + settings.ratio) * 0.5), false);
            }
            level.primitives.push_back({{"mesh", i},
                                        {"primitive", j},
                                        {"input_triangles", source_faces},
                                        {"target_triangles", target},
                                        {"status", accepted ? "accepted" : "source_retained"},
                                        {"reason", reason},
                                        {"input_faces_frozen_for_topology", frozen},
                                        {"attempts", std::move(log)}});
        }
    }
    return level;
}

int optimize(const Arguments& args, Events& events) {
    args.allow({"--out", "--levels", "--preset", "--ratio", "--events", "--cancel-file", "--visual-channel",
                "--visual-timeout", "--collapse-policy", "--lod-strategy"});
    if (args.positional.size() != 1 || args.get("--out").empty()) {
        throw InputError("usage: assetopt optimize input.glb --out new_directory [--levels 1|2|3|4] [--preset quality]");
    }
    const auto policy = args.get("--collapse-policy", "combined");
    if (policy != "combined" && policy != "map-only" && policy != "guard-only" && policy != "halo")
        throw InputError("unknown collapse policy");
    const auto lod_strategy = args.get("--lod-strategy", "independent");
    if (lod_strategy != "independent" && lod_strategy != "staged")
        throw InputError("unknown LOD strategy");
    if (lod_strategy == "staged" && policy != "combined")
        throw InputError("staged research requires combined protection");
    const auto requested_levels = args.get("--levels", "4");
    if (requested_levels.size() != 1 || requested_levels[0] < '1' || requested_levels[0] > '4') {
        throw InputError("--levels must be 1, 2, 3 or 4");
    }
    const unsigned count = static_cast<unsigned>(requested_levels[0] - '0');
    if (args.get("--preset", "quality") != "quality") throw InputError("only the quality preset is implemented");
    std::optional<double> override_ratio;
    if (!args.get("--ratio").empty()) {
        if (count != 1) throw InputError("--ratio requires --levels 1");
        const auto value = args.get("--ratio");
        std::size_t consumed{};
        try {
            override_ratio = std::stod(value, &consumed);
        } catch (const std::exception&) {
            throw InputError("--ratio must be a number between 0 and 1");
        }
        if (consumed != value.size() || !(*override_ratio > 0 && *override_ratio < 1)) {
            throw InputError("--ratio must be a number between 0 and 1");
        }
    }
    const auto cancel = path_from_utf8(args.get("--cancel-file"));
    const auto output = path_from_utf8(args.get("--out"));
    const auto input = path_from_utf8(args.positional[0]);
    const auto& backend = cpu_backend();
    const auto start = Clock::now();
    events.send("started", {{"stage", "P00"}, {"job_fraction", 0.0}});
    check_cancel(cancel);
    const Transaction transaction(output);
    const auto package = transaction.staging() / "package";
    fs::create_directory(package);
    const auto timeout_text = args.get("--visual-timeout", "180");
    if (timeout_text.empty() || timeout_text.size() > 3 ||
        !std::ranges::all_of(timeout_text, [](char c) { return c >= '0' && c <= '9'; }))
        throw InputError("invalid visual timeout");
    const int timeout = std::stoi(timeout_text);
    if (timeout < 1 || timeout > 300) throw InputError("visual timeout must be 1..300 seconds");
    VisualProvider visual(path_from_utf8(args.get("--visual-channel")), package, std::chrono::seconds(timeout));
    const auto checkpoint = [&] {
        check_cancel(cancel);
        if (Clock::now() - start > std::chrono::minutes(15)) throw ResourceLimit("job time budget");
    };
    const auto asset = read_glb(input);
    std::uint64_t work_bytes = 0;
    for (const auto& mesh : asset.scene.meshes)
        for (const auto& primitive : mesh.primitives) {
            // Conservative admission estimate for adjacency, QA, proposal and repair copies.
            work_bytes += primitive.corners.size() * 768ull +
                          primitive.wedge_count * (512ull + 96ull * primitive.attributes.size());
        }
    if (work_bytes > 1536ull * 1024 * 1024) throw ResourceLimit("estimated topology working set exceeds job budget");
    const auto before = measure(asset.scene);
    const double input_ms = milliseconds(start);
    events.send("progress", {{"stage", "P02"}, {"job_fraction", 0.04}});
    const auto source_intersections = measured_intersections(asset.scene, nullptr, nullptr, nullptr, checkpoint);
    auto repair = repair_scene(asset.scene, cancel);
    const auto repaired_intersections = measured_intersections(repair.scene, &asset.scene, &source_intersections,
                                                     &repair.origins, checkpoint);
    events.send("progress", {{"stage", "P03"}, {"job_fraction", 0.1}});
    const auto repaired = measure(repair.scene);
    if (world_bounds_delta(before.world_bounds, repaired.world_bounds) != 0.0) {
        throw std::runtime_error("repair changed world bounds");
    }
    fs::copy_file(input, package / "source_original.glb");
    write_glb(asset, repair.scene, package / "source_repaired.glb");
    {
        const auto decoded = read_glb(package / "source_repaired.glb");
        if (!equivalent_geometry(repair.scene, decoded.scene) || !equivalent_payload(asset, decoded)) {
            throw std::runtime_error("repaired reference changed during export roundtrip");
        }
    }
    write_json(package / "mapping.json", {{"schema_version", "1.0"}, {"primitives", std::move(repair.mapping)}});
    write_json(package / "repair_mask.json", {{"schema_version", "1.0"}, {"primitives", std::move(repair.mask)}});
    std::optional<DefectProtection> protection;
    std::optional<MeshAnalysis> replay_topology;
    ReplayOptions replay;
    bool replay_supported = false;
    const auto &repaired_scene = repair.scene;
    if (repaired_intersections.passed && repaired_scene.instances.size() == 1 &&
        repaired_scene.meshes.size() == 1 && repaired_scene.meshes.front().primitives.size() == 1 &&
        invertible_instance(repaired_scene.instances.front().world)) {
        const auto &p = repaired_scene.meshes.front().primitives.front();
        replay_topology = analyze(p);
        const auto &g = replay_topology->geometry;
        protection = protect_defects(p, *replay_topology, repaired_intersections, 0, 0, repair.origins[0][0],
                                     policy == "halo");
        // A partition with frozen triangles is only a subset of the obstacle surface.
        // Splits require a corner attribute transfer which endpoint replay cannot prove.
        std::vector<Index> first_wedge(p.positions.size(), no_origin);
        bool split = false;
        for (auto c : p.corners) {
            auto &first = first_wedge[c.vertex];
            if (first == no_origin)
                first = c.wedge;
            else if (first != c.wedge)
                split = true;
        }
        replay_supported =
            !split && !g.nonmanifold_edges && !g.inconsistent_winding_edges && !g.degenerate_triangles;
        if (replay_supported) {
            if (policy != "guard-only") {
                replay.fixed_vertices = protection->locked;
                replay.provenance_vertices = protection->provenance_vertices;
            }
            replay.components = replay_topology->face_component;
            replay.local_guard = policy != "map-only";
            replay.checkpoint = checkpoint;
        }
        protection->report["replay_supported"] = replay_supported;
        write_json(package / "protection.json", protection->report);
    }
    const double repair_ms = milliseconds(start) - input_ms;
    events.send("backend_selected", {{"stage", "P06"}, {"job_fraction", 0.18}, {"backend", backend.name()},
                                      {"device", "CPU"}, {"reason", "CPU baseline"}});
    auto accepted_lods = Json::array();
    auto candidates = Json::array();
    auto warnings = Json::array();
    auto validation = Json::array();
    std::size_t previous = repaired.geometry.triangles;
    bool all_targets_met = !repair.has_remaining_defects && visual.enabled();
    if (!visual.enabled()) warnings.push_back({{"code", "VISUAL_QA_UNVERIFIED"}});
    if (!repaired_intersections.findings.empty()) {
        all_targets_met = false;
        warnings.push_back({{"code","REFERENCE_INTERSECTION_FINDINGS"}});
    }
    if (!source_intersections.complete || !repaired_intersections.passed)
        warnings.push_back({{"code","INTERSECTION_REFERENCE_UNVERIFIED"}});
    if (repair.has_remaining_defects) warnings.push_back({{"code", "INPUT_TOPOLOGY_UNREPAIRED"}});
    struct StageSeed {
        std::vector<Corner> corners;
        std::vector<Index> repaired_faces;
        std::string digest;
    };
    std::optional<StageSeed> seed;
    for (unsigned id = 0; id < count; ++id) {
        check_cancel(cancel);
        const auto lod_start = Clock::now();
        auto settings = levels[id];
        if (override_ratio) settings.ratio = *override_ratio;
        events.send("progress", {{"stage", "P06"}, {"lod", id}, {"job_fraction", 0.18 + 0.8 * id / count}});
        const auto label = "LOD" + std::to_string(id);
        const auto file = label + ".glb";
        const auto requested_ratio = settings.ratio;
        std::size_t target = 0;
        for (const auto& mesh : repair.scene.meshes)
            for (const auto& primitive : mesh.primitives) {
                target += target_for(primitive.corners.size() / 3, requested_ratio);
            }
        Json record = {{"lod", id},
                       {"target_triangles", target},
                       {"target_ratio", requested_ratio},
                       {"primitives", Json::array()},
                       {"metrics", stats_json(repaired)},
                       {"triangle_reduction_fraction", 0},
                       {"status", "skipped"},
                       {"visual_attempts", Json::array()}};
        const bool staged = id == 1 && seed.has_value();
        std::optional<SceneAsset> working;
        auto working_replay = replay;
        std::vector<Index> working_components;
        if (staged) {
            working = repair.scene;
            auto &p = working->meshes.front().primitives.front();
            p.corners = std::move(seed->corners);
            working_components = analyze(p).face_component;
            working_replay.components = working_components;
            record["working_seed_sha256"] = seed->digest;
        }
        record["working_surface"] = staged ? "verified_LOD0" : "repaired";
        record["quality_reference"] = "repaired";
        if (id == 1 && lod_strategy == "staged" && !staged)
            record["staged_skip_reason"] = "requires_visually_verified_guarded_LOD0_with_exact_lineage";
        TriedPlans tried;
        struct Prepared {
            std::string id, digest, kind;
            fs::path path;
            SceneStats stats;
            std::uintmax_t bytes;
            Json geometry;
            std::optional<StageSeed> next_seed;
            std::vector<Index> stable_origins;
        };
        std::vector<Prepared> prepared;
        std::set<std::string> digests;
        const auto staging = transaction.staging();
        std::string reason = "NO_GEOMETRY_CANDIDATE";
        bool provider_error = false;

        const auto prepare = [&](const SceneAsset &scene, const SceneAsset &reference,
                                 const std::string &candidate_id, const std::string &kind,
                                 std::optional<fs::path> copy_from = {},
                                 const std::vector<Index> *exact_slots = nullptr) -> std::optional<Prepared> {
            checkpoint();
            const auto metrics = measure(scene);
            const auto delta = world_bounds_delta(before.world_bounds, metrics.world_bounds);
            if (delta > settings.limits.maximum) {
                reason = "WORLD_BOUNDS_LIMIT";
                return {};
            }
            const bool original = kind == "original_compatible";
            const auto& inventory = original ? source_intersections : repaired_intersections;
            const auto& intersection_reference = original ? asset.scene : repair.scene;
            auto& evidence = record["intersections"][candidate_id];
            if (!inventory.complete || !repaired_intersections.complete || (!original && !repaired_intersections.passed)) {
                reason = "INTERSECTION_REFERENCE_UNVERIFIED";
                evidence = {{"status","reference_unverified"}};
                return {};
            }
            const bool stable_slots = exact_slots && policy != "guard-only" && policy != "map-only";
            const auto lineage = stable_slots ? FaceOrigins{{*exact_slots}}
                                              : intersection_origins(intersection_reference, scene, true);
            if (exact_slots)
                evidence["face_lineage"] = stable_slots ? "stable_repaired_slots" : "unique_geometry_v5";
            const auto native = measured_intersections(scene, &intersection_reference, &inventory, &lineage, checkpoint);
            evidence["native"] = native.report;
            if (!native.passed) {
                evidence["local_examples"] = witness_patch(scene, native.report.at("representatives"));
                reason = "INTERSECTION_NATIVE_REJECTED";
                return {};
            }
            const auto path = staging / (candidate_id + ".glb");
            if (copy_from)
                fs::copy_file(*copy_from, path);
            else
                write_glb(asset, scene, path, PositionEncoding::preserve_exact_u16);
            const auto decoded = read_glb(path);
            if (!equivalent_geometry(scene, decoded.scene) || !equivalent_payload(asset, decoded)) {
                reason = "DECODE_ROUNDTRIP_MISMATCH";
                fs::remove(path);
                return {};
            }
            // equivalent_geometry above proves a bijection of corner topology,
            // unchanged per-face corner order, attributes and instance transforms.
            const auto decoded_scan = measured_intersections(decoded.scene, &intersection_reference, &inventory, &lineage, checkpoint);
            evidence["decoded"] = decoded_scan.report;
            if (!decoded_scan.passed) {
                reason = "INTERSECTION_DECODED_REJECTED";
                fs::remove(path);
                return {};
            }
            if (exact_slots) {
                auto original_lineage = lineage;
                for (auto &f : original_lineage[0][0])
                    if (f != no_origin)
                        f = repair.origins[0][0].at(f);
                const auto original_scan = measured_intersections(
                    decoded.scene, &asset.scene, &source_intersections, &original_lineage, checkpoint);
                evidence["decoded_original"] = original_scan.report;
                if (!original_scan.passed) {
                    reason = "INTERSECTION_ORIGINAL_REJECTED";
                    evidence["local_examples"] =
                        witness_patch(decoded.scene, original_scan.report.at("representatives"));
                    fs::remove(path);
                    return {};
                }
            }
            auto geometry = Json::array();
            bool valid = true;
            for (std::size_t m = 0; m < decoded.scene.meshes.size(); ++m) {
                const auto& parts = decoded.scene.meshes[m].primitives;
                for (std::size_t j = 0; j < parts.size(); ++j) {
                    auto q = compare(reference.meshes[m].primitives[j], parts[j], settings.limits);
                    if (kind == "repaired_reference") {
                        // P03 verified these intentional topology edits while preserving
                        // the surface. Keep the original findings in the evidence.
                        for (const auto* edit : {"component_count_changed", "boundary_edges_changed"}) {
                            if (std::erase(q.violations, edit)) {
                                // The clean-reference check below also covers new defects.
                                record["fallback_topology_edits"].push_back(edit);
                            }
                        }
                    }
                    valid &= q.violations.empty();
                    geometry.push_back(metrics_json(q, settings.limits));
                }
            }
            if (!valid) {
                reason = "DECODED_GEOMETRY_REJECTED";
                fs::remove(path);
                return {};
            }
            auto digest = sha256_file(path);
            evidence["sha256"] = digest;
            if (!digests.insert(digest).second) {
                fs::remove(path);
                return {};
            }
            return Prepared{candidate_id,        std::move(digest),   kind, path, metrics,
                            fs::file_size(path), std::move(geometry), {}, {}};
        };

        // Plan all ratios and freeze their order before opening any final view.
        // At most one full candidate is built in memory at a time.
        const std::array ratios{requested_ratio, 1 - (1 - requested_ratio) / 3,
                                1 - (1 - requested_ratio) / 6, (requested_ratio + 0.40) * 0.5};
        events.send("progress", {{"stage", "P14"}, {"lod", id}, {"job_fraction", 0.18 + 0.8 * (id + 0.3) / count}});
        const auto native_started = Clock::now();
        for (std::size_t pass = 0; pass < (id == 1 ? ratios.size() : ratios.size() - 1); ++pass) {
            settings.ratio = ratios[pass];
            const bool proactive = staged || (replay_supported && !repaired_intersections.findings.empty());
            const auto attempt = [&](bool force, const std::string &name) {
                auto candidate =
                    build_level(staged ? *working : repair.scene, settings, backend, tried, checkpoint,
                                replay_supported ? &working_replay : nullptr, force, repair.scene);
                if (staged) {
                    for (auto &f : candidate.origins)
                        if (f != no_origin)
                            f = seed->repaired_faces.at(f);
                }
                for (auto &primitive : candidate.primitives) {
                    primitive["pass"] = pass;
                    primitive["candidate_id"] = name;
                    record["primitives"].push_back(std::move(primitive));
                }
                const auto triangles = measure(candidate.scene).geometry.triangles;
                if (triangles >= previous || (id && !distinct_lod(previous, triangles))) {
                    if (triangles < repaired.geometry.triangles)
                        reason = triangles >= previous ? "COST_NOT_LOWER" : "BELOW_DISTINCT_REDUCTION";
                    return false;
                }
                auto entry = prepare(candidate.scene, repair.scene, name, "optimized", {},
                                     candidate.origins.empty() ? nullptr : &candidate.origins);
                if (entry) {
                    if (policy == "combined" || policy == "halo") entry->stable_origins = candidate.origins;
                    if (id == 0 && count > 1 && visual.enabled() && lod_strategy == "staged" &&
                        !candidate.origins.empty())
                        entry->next_seed = StageSeed{std::move(candidate.scene.meshes[0].primitives[0].corners),
                                                     std::move(candidate.origins), entry->digest};
                    prepared.push_back(std::move(*entry));
                    return false;
                }
                return !entry && reason == "INTERSECTION_NATIVE_REJECTED";
            };
            const auto name = label + "-plan-" + std::to_string(pass);
            if (attempt(proactive, name) && !proactive && replay_supported)
                attempt(true, name + "-guard");
        }
        std::ranges::sort(prepared, [](const Prepared& a, const Prepared& b) {
            return std::tie(a.stats.geometry.triangles, a.stats.geometry.render_vertices, a.bytes, a.id) <
                   std::tie(b.stats.geometry.triangles, b.stats.geometry.render_vertices, b.bytes, b.id);
        });
        record["preparation_ms"] = milliseconds(native_started);
        record["ranked_candidates"] = Json::array();
        for (const auto& item : prepared) {
            record["ranked_candidates"].push_back({{"candidate_id", item.id}, {"sha256", item.digest},
                {"metrics", stats_json(item.stats)}, {"bytes", item.bytes}, {"decoded_quality", item.geometry}});
        }
        record["candidate_ids_finalized_before_visual"] = true;

        const auto verify = [&](const Prepared& item) {
            if (!visual.enabled()) return true;
            events.send("progress",
                        {{"stage", "P11"}, {"lod", id}, {"job_fraction", 0.18 + 0.8 * (id + 0.5) / count}});
            for (bool final : {false, true}) {
                auto check = visual.evaluate(id, final, item.path, item.id, item.digest, item.kind == "original_compatible",
                                             checkpoint);
                const auto verdict = check.at("status").get<std::string>();
                record["visual_attempts"].push_back({{"candidate_id", item.id}, {"sha256", item.digest},
                    {"triangles", item.stats.geometry.triangles}, {"bytes", item.bytes}, {"check", std::move(check)}});
                if (verdict == "passed") continue;
                provider_error = verdict != "rejected";
                reason = provider_error ? "VISUAL_PROVIDER_ERROR" :
                         final ? "VISUAL_FINAL_REJECTED" : "VISUAL_SELECTION_REJECTED";
                return false;
            }
            return true;
        };

        std::optional<Prepared> selected;
        for (auto& item : prepared) {
            if (verify(item)) {
                selected = std::move(item);
                break;
            }
            if (provider_error) break;
        }
        if (!selected && !provider_error && id == 0) {
            const auto search_failure = reason;
            record["fallback_reason"] = search_failure;
            const bool surface_repaired = !equivalent_geometry(asset.scene, repair.scene);
            for (const auto* kind : {"repaired_reference", "original_compatible"}) {
                const bool use_original = std::string_view(kind) == "original_compatible";
                if (!use_original && !surface_repaired) continue;
                const auto& fallback_scene = use_original ? asset.scene : repair.scene;
                if (use_original ? repair.has_source_defects : repair.has_remaining_defects) {
                    record["fallback_checks"].push_back({{"kind", kind}, {"status", "residual_topology_defects"}});
                    if (prepared.empty()) reason = "FALLBACK_TOPOLOGY_DEFECTS";
                    continue;
                }
                auto fallback = prepare(fallback_scene, asset.scene, label + "-" + kind, kind,
                    package / (use_original ? "source_original.glb" : "source_repaired.glb"));
                const bool passed = fallback && verify(*fallback);
                record["fallback_checks"].push_back({{"kind", kind}, {"status", passed ? "passed" :
                    fallback ? reason : "geometry_rejected_or_duplicate"}});
                if (passed) {
                    selected = std::move(fallback);
                    break;
                }
                if (fallback) fs::remove(fallback->path);
                if (provider_error) break;
            }
        }
        bool is_fallback = false;
        if (selected) {
            const auto& item = *selected;
            const auto triangles = item.stats.geometry.triangles;
            is_fallback = item.kind != "optimized";
            const bool target_met = !is_fallback && triangles <= target;
            all_targets_met &= target_met;
            fs::rename(item.path, package / file);
            if (sha256_file(package / file) != item.digest)
                throw std::runtime_error("candidate content changed before publishing");
            const double reduction = 1 - double(triangles) / before.geometry.triangles;
            record["status"] = is_fallback ? "fallback" : "accepted";
            record["selected_candidate_id"] = item.id;
            record["decoded_quality"] = item.geometry;
            record["metrics"] = stats_json(item.stats);
            record["target_met"] = target_met;
            record["world_bounds_delta_over_diagonal"] = world_bounds_delta(before.world_bounds, item.stats.world_bounds);
            record["triangle_reduction_fraction"] = reduction;
            accepted_lods.push_back({{"lod", id}, {"file", file}, {"triangles", triangles}, {"bytes", item.bytes},
                {"target_met", target_met}, {"fallback", is_fallback}, {"kind", item.kind},
                {"triangle_reduction_fraction", reduction}, {"candidate_id", item.id}, {"sha256", item.digest},
                {"verification", visual.enabled() ? "sampled_visual" : "geometry_only"}});
            if (is_fallback) {
                accepted_lods.back()["fallback_reason"] = record.at("fallback_reason");
                warnings.push_back({{"lod", id}, {"code", "LOD0_REFERENCE_FALLBACK"}, {"kind", item.kind}});
            } else if (!target_met) {
                warnings.push_back({{"lod", id}, {"code", "LOD_BUDGET_UNMET"}});
            }
            validation.push_back({{"lod", id}, {"candidate_id", item.id}, {"sha256", item.digest},
                {"geometry_and_corner_streams", "matched"}, {"decoder", "cgltf"}});
            if (!item.stable_origins.empty()) {
                auto rows = Json::array();
                for (auto f : item.stable_origins) {
                    if (f == no_origin) rows.push_back(nullptr);
                    else {
                        const auto original = repair.origins.at(0).at(0).at(f);
                        rows.push_back({f, original == no_origin ? Json(nullptr) : Json(original)});
                    }
                }
                record["decoded_face_lineage"] = {{"sha256", item.digest}, {"mesh", 0}, {"primitive", 0},
                    {"columns", {"repaired_face", "original_face"}}, {"faces", std::move(rows)}};
            }
            if (id == 0 && selected->next_seed)
                seed = std::move(selected->next_seed);
            previous = triangles;
        } else {
            all_targets_met = false;
            record["reason"] = reason;
            warnings.push_back({{"lod", id}, {"code", reason}});
        }
        for (const auto& item : prepared) {
            if (!item.path.empty()) fs::remove(item.path);
        }
        record["duration_ms"] = milliseconds(lod_start);
        candidates.push_back(std::move(record));
        if (is_fallback || provider_error || (id == 0 && accepted_lods.empty())) break;
    }
    const bool failed = accepted_lods.empty();
    const char* status = failed ? "failed" : all_targets_met ? "success" : "partial";
    const auto failure_message =
        failed ? "No compatible LOD0: " + candidates.front().value("reason", std::string("validation failed"))
               : std::string();
    auto errors = Json::array();
    if (failed) errors.push_back({{"code", "NO_VALID_LOD0"}, {"message", failure_message}});
    const Json report = {
        {"schema_version", "4.0"},
        {"status", status},
        {"input",
         {{"file", utf8(input.filename())},
          {"bytes", fs::file_size(input)},
          {"metrics", stats_json(before)},
          {"pivots", pivots_json(asset.scene)}}},
        {"classification", "static_glb"},
        {"resolved_config",
         {{"preset", "quality"},
          {"levels", count},
          {"attempts_per_primitive_per_level", 12},
          {"max_visual_requests_per_job", 30},
          {"ranking", {"triangles", "render_vertices", "glb_bytes", "candidate_id"}},
          {"min_inter_lod_reduction", min_inter_lod_reduction},
          {"visual_timeout_seconds", timeout},
          {"wall_time_seconds", 900},
          {"estimated_working_set_limit_bytes", 1536ull * 1024 * 1024},
          {"visual_iou_limits", silhouette_limits},
          {"linear_rgb_mae_max", 0.04},
          {"hole_pixel_floor", 4},
          {"hole_pixel_fraction", 0.0005}}},
        {"execution_environment", environment()},
        {"lod_strategy", lod_strategy},
        {"collapse_policy", policy},
        {"protection_map", protection ? Json("protection.json") : Json(nullptr)},
        {"compute_plan", {{"simplification", backend.name()}, {"quality", "cpu/bidirectional_sampling"}}},
        {"intersections",
         {{"original", source_intersections.report}, {"repaired", repaired_intersections.report}}},
        {"analysis", {{"original", std::move(repair.before)}, {"repaired", std::move(repair.after)}}},
        {"repair",
         {{"metrics", stats_json(repaired)},
          {"actions", std::move(repair.actions)},
          {"source_original", "source_original.glb"},
          {"source_repaired", "source_repaired.glb"},
          {"mapping", "mapping.json"},
          {"mask", "repair_mask.json"}}},
        {"quality",
         {{"distance", "bidirectional deterministic point-to-triangle sampling in primitive local coordinates"},
          {"normal", "sampled shading normals, or geometric normals when absent"},
          {"visual", visual.enabled() ? "provider_required" : "unverified"},
          {"visual_reason",
           visual.enabled() ? "six selection views and two final validation views required for every published LOD"
                            : "standalone geometry-only verification"}}},
        {"lod_candidates", std::move(candidates)},
        {"accepted_lods", accepted_lods},
        {"export_validation", std::move(validation)},
        {"warnings", std::move(warnings)},
        {"errors", std::move(errors)},
        {"performance",
         {{"input_ms", input_ms},
          {"analyze_and_repair_ms", repair_ms},
          {"visual_wait_ms", visual.wait_ms()},
          {"native_ms", milliseconds(start) - visual.wait_ms()},
          {"total_before_publish_ms", milliseconds(start)}}},
        {"resource_accounting", resources()},
        {"estimated_working_set_bytes", work_bytes}};
    const Json manifest = {{"schema_version", "4.0"},
                           {"status", status},
                           {"report", "report.json"},
                           {"coordinate_frame", {{"up", "Y"}, {"handedness", "right"}, {"unit_scale_m", 1}}},
                           {"lods", accepted_lods}};
    write_json(package / "report.json", report);
    write_json(package / "manifest.json", manifest);
    for (const auto& lod : accepted_lods) {
        if (sha256_file(package / lod.at("file").get<std::string>()) != lod.at("sha256").get<std::string>())
            throw std::runtime_error("verified output changed before package publication");
    }
    check_cancel(cancel);
    transaction.publish(package);
    const auto published = utf8(output / "manifest.json");
    if (events.enabled()) {
        Json fields = {{"status", status}, {"job_fraction", 1.0}, {"manifest", published}};
        if (failed) fields.update({{"code", "NO_VALID_LOD0"}, {"message", failure_message}});
        events.send("finished", std::move(fields));
    }
    else emit({{"status", status}, {"manifest", published}, {"accepted_lods", accepted_lods.size()}});
    return failed ? 4 : all_targets_met ? 0 : 2;
}

int resolve_manifest(const fs::path& path) {
    const auto manifest = read_json(path);
    if (manifest.at("schema_version") != "4.0" || manifest.at("report") != "report.json" ||
        (manifest.at("status") != "success" && manifest.at("status") != "partial" &&
         manifest.at("status") != "failed")) {
        throw InputError("unsupported manifest contract");
    }
    const auto& lods = manifest.at("lods");
    if (!lods.is_array() || lods.empty() != (manifest.at("status") == "failed") ||
        (!lods.empty() && lods.front().at("lod") != 0)) {
        throw InputError("invalid manifest levels");
    }
    const auto report = read_json(path.parent_path() / "report.json");
    if (report.at("schema_version") != manifest.at("schema_version") || report.at("accepted_lods") != lods ||
        report.at("status") != manifest.at("status")) {
        throw InputError("report does not match manifest");
    }
    int previous_id = -1;
    std::size_t previous_count = std::numeric_limits<std::size_t>::max();
    for (const auto& lod : lods) {
        const int id = lod.at("lod").get<int>();
        if (id <= previous_id || id > 3) throw InputError("invalid LOD number or order");
        const std::string expected = "LOD" + std::to_string(id) + ".glb";
        if (lod.at("file") != expected) throw InputError("invalid manifest filename");
        const auto verification = lod.at("verification").get<std::string>();
        const auto kind = lod.at("kind").get<std::string>();
        const auto fallback = lod.at("fallback").get<bool>();
        const auto target_met = lod.at("target_met").get<bool>();
        const auto candidate_id = lod.at("candidate_id").get<std::string>();
        const auto digest = lod.at("sha256").get<std::string>();
        const auto reduction = lod.at("triangle_reduction_fraction").get<double>();
        if ((verification != "sampled_visual" && verification != "geometry_only") ||
            (verification == "sampled_visual") != (report.at("quality").at("visual") == "provider_required") ||
            (!fallback && kind != "optimized") || (fallback &&
                ((kind != "repaired_reference" && kind != "original_compatible") ||
                 id != 0 || lods.size() != 1 || target_met || lod.at("fallback_reason").get<std::string>().empty())) ||
            (manifest.at("status") == "success" && (verification != "sampled_visual" || fallback || !target_met)) ||
            candidate_id.empty() || digest.size() != 64 || !std::isfinite(reduction) || reduction < 0 || reduction > 1 ||
            (!fallback && reduction == 0) || (kind == "original_compatible" && reduction != 0)) {
            throw InputError("invalid LOD verification status");
        }
        const auto& candidates = report.at("lod_candidates");
        const auto entry = std::ranges::find_if(candidates, [&](const auto& c) { return c.at("lod") == id; });
        if (entry == candidates.end() || entry->at("status") != (fallback ? "fallback" : "accepted") ||
            entry->at("selected_candidate_id") != lod.at("candidate_id"))
            throw InputError("selected LOD missing or different in report");
        const auto& scan = entry->at("intersections").at(candidate_id);
        if (scan.at("sha256") != digest || report.at("intersections").at("original").at("complete") != true ||
            report.at("intersections").at("repaired").at("complete") != true ||
            (kind != "original_compatible" && report.at("intersections").at("repaired").at("status") != "passed"))
            throw InputError("missing intersection reference or file binding");
        for (const auto phase : {"native", "decoded"})
            if (scan.at(phase).at("status") != "passed" || scan.at(phase).at("complete") != true)
                throw InputError("missing complete intersection evidence");
        if (scan.contains("face_lineage") || scan.contains("decoded_original") ||
            entry->value("working_surface", std::string{}) == "verified_LOD0") {
            const auto &original_gate = scan.at("decoded_original");
            if (original_gate.at("status") != "passed" || original_gate.at("complete") != true)
                throw InputError("original intersection verification incomplete");
        }
        if (entry->value("working_surface", std::string{}) == "verified_LOD0" &&
            (id != 1 || previous_id != 0 || lods.front().at("sha256") != entry->at("working_seed_sha256") ||
             lods.front().at("fallback") != false || lods.front().at("verification") != "sampled_visual" ||
             verification != "sampled_visual" || entry->at("quality_reference") != "repaired"))
            throw InputError("staged working seed does not match verified LOD0");
        if (entry->contains("decoded_face_lineage")) {
            const auto& map = entry->at("decoded_face_lineage");
            if (map.at("sha256") != digest || !map.at("faces").is_array() ||
                map.at("faces").size() != lod.at("triangles").get<std::size_t>())
                throw InputError("decoded face lineage differs from selected file");
        }
        if (verification == "sampled_visual") {
            const auto& attempts = entry->at("visual_attempts");
            if (attempts.size() < 2) throw InputError("missing selection or final validation");
            for (unsigned i = 0; i < 2; ++i) {
                const auto& attempt = attempts.at(attempts.size() - 2 + i);
                const auto& check = attempt.at("check");
                if (attempt.at("triangles") != lod.at("triangles") || attempt.at("bytes") != lod.at("bytes") ||
                    attempt.at("candidate_id") != lod.at("candidate_id") || check.at("candidate_id") != lod.at("candidate_id") ||
                    attempt.at("sha256") != lod.at("sha256") || check.at("sha256") != lod.at("sha256") ||
                    check.at("status") != "passed" || check.at("phase") != (i ? "final" : "selection"))
                    throw InputError("visual evidence mismatch");
            }
        }
        const auto file = path.parent_path() / expected;
        if (sha256_file(file) != digest) throw InputError("published GLB SHA-256 mismatch");
        const auto stats = measure(read_glb(file).scene);
        if ((previous_id != -1 && !distinct_lod(previous_count, stats.geometry.triangles)) ||
            stats.geometry.triangles != lod.at("triangles") ||
            fs::file_size(file) != lod.at("bytes")) throw InputError("GLB size or triangle count does not match manifest");
        previous_id = id;
        previous_count = stats.geometry.triangles;
    }
    const bool failed = manifest.at("status") == "failed";
    emit({{"status", failed ? "diagnostic_valid" : "valid"}, {"package_status", manifest.at("status")},
          {"lod_count", lods.size()}});
    return failed ? 4 : 0;
}

void roundtrip(const fs::path& input, const fs::path& output) {
    const Transaction transaction(output);
    const auto staged = transaction.staging() / "roundtrip.glb";
    const auto asset = read_glb(input);
    write_glb(asset, asset.scene, staged);
    const auto decoded = read_glb(staged);
    if (!equivalent_geometry(asset.scene, decoded.scene) || !equivalent_payload(asset, decoded)) {
        throw std::runtime_error("roundtrip changed the source scene");
    }
    transaction.publish(staged);
    emit({{"status", "success"}, {"output", utf8(output)}, {"metrics", stats_json(measure(decoded.scene))}});
}

void compare_paths(const std::string& a, const std::string& b) {
    const auto source = read_glb(path_from_utf8(a));
    const auto candidate = read_glb(path_from_utf8(b));
    if (!same_primitive_layout(source.scene, candidate.scene)) throw InputError("quality requires matching primitive layout");
    auto metrics = Json::array();
    for (std::size_t i = 0; i < source.scene.meshes.size(); ++i) {
        const auto& left = source.scene.meshes[i].primitives;
        const auto& right = candidate.scene.meshes[i].primitives;
        for (std::size_t j = 0; j < left.size(); ++j) {
            metrics.push_back({{"mesh", i}, {"primitive", j},
                               {"quality", metrics_json(compare(left[j], right[j], levels.front().limits), levels.front().limits)}});
        }
    }
    const auto before = measure(source.scene), after = measure(candidate.scene);
    emit({{"input", stats_json(before)}, {"output", stats_json(after)}, {"primitives", std::move(metrics)},
          {"same_pivots", pivots_json(source.scene) == pivots_json(candidate.scene)},
          {"same_payload", equivalent_payload(source, candidate)},
          {"world_bounds_delta_over_diagonal", world_bounds_delta(before.world_bounds, after.world_bounds)}});
}

}

std::string utf8(const std::filesystem::path& path) {
    const auto bytes = path.u8string();
    return {bytes.begin(), bytes.end()};
}

int run_application(const std::vector<std::string>& arguments, bool worker) {
    std::signal(SIGINT, on_interrupt);
    Events events;
    try {
        const auto command = arguments.empty() ? "--help" : arguments.front();
        const auto args = parse(arguments);
        if (command == "optimize") {
            const auto output = args.get("--out");
            if (worker || args.get("--events") == "stdout") {
                events.enable(output.empty() ? "assetopt" : utf8(path_from_utf8(output).filename()));
            }
            if (!args.get("--events").empty() && args.get("--events") != "stdout") {
                throw InputError("only --events stdout is implemented");
            }
            return optimize(args, events);
        }
        if (command == "version" || command == "--version") {
            args.allow({"--json"});
            if (!args.positional.empty()) throw InputError("version does not take positional arguments");
            if (args.get("--json") == "true") emit(environment());
            else std::cout << "assetopt " AO_VERSION "\n";
        } else if (command == "capabilities") {
            args.allow({"--json"});
            if (!args.positional.empty()) throw InputError("capabilities does not take positional arguments");
            emit({{"execution_environment", environment()},
                  {"backend", cpu_backend().name()},
                  {"formats", {"glb"}},
                  {"glb_input_extensions", {"KHR_mesh_quantization", "KHR_texture_transform", "EXT_texture_webp"}},
                  {"max_lods", 4},
                  {"intersection_qa", "bounded_world_bvh_exact_signs"},
                  {"local_collapse_guard", "refit_bvh_single_primitive_one_wedge_per_vertex"},
                  {"lod_generation", {"independent_default", "staged_lod1_research"}},
                  {"gpu_backends", Json::array()},
                  {"worker_events", "jsonl"},
                  {"visual_qa", "optional_job_channel_v1"}});
        } else if (worker) {
            throw InputError("worker expects optimize, version or capabilities");
        } else if (command == "inspect" || command == "validate") {
            args.allow({"--report"});
            if (args.positional.size() != 1) throw InputError(command + " expects one path");
            const auto path = path_from_utf8(args.positional[0]);
            if (command == "validate" && path.extension() == ".json") {
                args.allow({});
                return resolve_manifest(path);
            }
            const auto asset = read_glb(path);
            Json result = {{"status", command == "validate" ? "valid" : "inspected"},
                {"metrics", stats_json(measure(asset.scene))}, {"pivots", pivots_json(asset.scene)}};
            if (command == "inspect") result["analysis"] = analyze_scene(asset.scene);
            if (!args.get("--report").empty()) {
                const Transaction transaction(path_from_utf8(args.get("--report")));
                const auto staged = transaction.staging() / "report.json";
                write_json(staged, result);
                transaction.publish(staged);
            }
            emit(result);
        } else if (command == "intersections") {
            args.allow({});
            if (args.positional.empty() || args.positional.size()>2) throw InputError("intersections source.glb [candidate.glb]");
            const auto source=read_glb(path_from_utf8(args.positional[0]));
            const auto poll=[] { check_cancel({}); };
            const auto base=measured_intersections(source.scene,nullptr,nullptr,nullptr,poll);
            Json report={{"original",base.report}};
            bool passed=base.complete;
            if (args.positional.size()==2) {
                const auto file=path_from_utf8(args.positional[1]);
                const auto candidate=read_glb(file);
                const auto lineage=intersection_origins(source.scene,candidate.scene,false);
                const auto scan=measured_intersections(candidate.scene,&source.scene,&base,&lineage,poll);
                report["candidate"]=scan.report;
                report["sha256"]=sha256_file(file);
                passed=scan.passed;
            }
            report["process_memory"]=resources();
            emit(report);
            return passed ? 0 : 4;
        } else if (command == "diagnose") {
            args.allow({"--out", "--strategy", "--ratio", "--lod"});
            if (args.positional.size() != 1 || args.get("--out").empty()) throw InputError("diagnose needs input and --out report.json");
            const auto strategy = args.get("--strategy", "baseline");
            if (strategy != "baseline" && strategy != "endpoints" && strategy != "ring" && strategy != "guarded" &&
                strategy != "components" && strategy != "folds" && strategy != "regularize" && strategy != "permissive")
                throw InputError("unknown diagnostic strategy");
            const auto ratio_text = args.get("--ratio", "0.4");
            std::size_t consumed{};
            double ratio{};
            try { ratio = std::stod(ratio_text, &consumed); }
            catch (const std::exception&) { throw InputError("invalid diagnostic ratio"); }
            const auto lod = args.get("--lod","0");
            if (lod.size() != 1 || lod[0] < '0' || lod[0] > '3') throw InputError("diagnostic level must be 0..3");
            if (!(ratio > 0 && ratio < 1) || consumed != ratio_text.size()) throw InputError("invalid diagnostic ratio");
            const Transaction tx(path_from_utf8(args.get("--out")));
            const auto report = diagnose_reduction(path_from_utf8(args.positional.front()), tx.staging(), ratio, strategy, levels.at(lod[0]-'0').limits);
            const auto file = tx.staging() / "trace.json";
            write_json(file, report);
            tx.publish(file);
        } else if (command == "roundtrip") {
            args.allow({"--out"});
            if (args.positional.size() != 1 || args.get("--out").empty()) throw InputError("roundtrip expects input and --out");
            roundtrip(path_from_utf8(args.positional[0]), path_from_utf8(args.get("--out")));
        } else if (command == "quality") {
            args.allow({});
            if (args.positional.size() != 2) throw InputError("quality expects source and candidate GLB paths");
            compare_paths(args.positional[0], args.positional[1]);
        } else if (command == "--help") {
            std::cout << "assetopt <version|capabilities|inspect|validate|roundtrip|optimize|quality|intersections|diagnose>\n";
        } else {
            throw InputError("unknown command: " + command);
        }
        return 0;
    } catch (const std::exception& error) {
        const bool cancelled = dynamic_cast<const Cancelled*>(&error) != nullptr;
        const bool limited = dynamic_cast<const ResourceLimit*>(&error) != nullptr;
        const bool invalid = dynamic_cast<const InputError*>(&error) != nullptr ||
                             dynamic_cast<const Json::exception*>(&error) != nullptr;
        const char* status = cancelled ? "cancelled" : "failed";
        const char* code = cancelled ? "CANCELLED"
                           : limited ? "RESOURCE_LIMIT"
                           : invalid ? "INVALID_OR_UNSUPPORTED_INPUT"
                                     : "PROCESSING_ERROR";
        events.send("finished", {{"status", status}, {"code", code}, {"message", error.what()}});
        std::cerr << code << ": " << error.what() << '\n';
        return cancelled ? 130 : limited ? 5 : invalid ? 3 : 4;
    }
}

}
