#include "assetopt/application.hpp"

#include "assetopt/backend.hpp"
#include "assetopt/build_info.hpp"
#include "assetopt/glb.hpp"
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
        fields["schema_version"] = "1.0";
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
    Json mask = Json::array();
    bool has_remaining_defects{};
};

RepairJob repair_scene(const SceneAsset& scene, const fs::path& cancel) {
    RepairJob result{scene};
    for (std::size_t i = 0; i < scene.meshes.size(); ++i) {
        const auto& source = scene.meshes[i].primitives;
        for (std::size_t j = 0; j < source.size(); ++j) {
            check_cancel(cancel);
            const auto diagnosed = analyze(source[j]);
            result.before.push_back(analysis_json(source[j], diagnosed, i, j));
            auto changed = repair_conservatively(source[j], diagnosed);
            const auto checked = analyze(changed.reference);
            result.after.push_back(analysis_json(changed.reference, checked, i, j));
            result.has_remaining_defects |= checked.geometry.degenerate_triangles > 0 ||
                checked.geometry.nonmanifold_edges > 0 || checked.geometry.inconsistent_winding_edges > 0 ||
                !checked.bow_ties.empty() || !checked.equivalent_faces.empty();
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

std::vector<Index> new_defect_neighborhood(const Primitive& source, const Primitive& candidate) {
    const auto original_edges = edge_incidence(source);
    const auto after_edges = edge_incidence(candidate);
    std::vector<bool> seeds(source.positions.size());
    for (const auto& [edge, use] : after_edges) {
        const auto old = original_edges.find(edge);
        const auto original_count = old == original_edges.end() ? 0u : old->second.count;
        const bool new_nonmanifold = use.count > 2 && use.count > original_count;
        const bool new_winding = use.count == 2 && use.orientation != 0 &&
            (original_count != 2 || old->second.orientation == 0);
        if (new_nonmanifold || new_winding) seeds[edge.first] = seeds[edge.second] = true;
    }
    auto locked = seeds;
    for (const auto& [edge, _] : original_edges) {
        if (seeds[edge.first] || seeds[edge.second]) locked[edge.first] = locked[edge.second] = true;
    }
    std::vector<Index> result;
    for (Index i = 0; i < locked.size(); ++i) if (locked[i]) result.push_back(i);
    return result;
}

Json locks_json(const SimplificationLocks& locks) {
    return {{"locked_render_vertices", locks.total}, {"boundary", locks.boundary}, {"bounds_extrema", locks.extrema},
        {"attribute_or_topology_split", locks.render_splits}, {"adaptive_topology", locks.additional}};
}

struct LevelCandidate {
    SceneAsset scene;
    Json primitives = Json::array();
    std::size_t target{};
};

LevelCandidate build_level(const SceneAsset& source, const Level& settings,
                           const SimplificationBackend& backend, const fs::path& cancel) {
    LevelCandidate level;
    level.scene = source;
    for (std::size_t i = 0; i < source.meshes.size(); ++i) {
        for (std::size_t j = 0; j < source.meshes[i].primitives.size(); ++j) {
            const auto& primitive = source.meshes[i].primitives[j];
            const auto source_faces = primitive.corners.size() / 3;
            const auto target = target_for(source_faces, settings.ratio);
            level.target += target;
            auto log = Json::array();
            bool accepted = false;
            std::string reason = "no_candidate_passed";
            const auto diagnosed = analyze(primitive);
            const auto partition = partition_faces(primitive, diagnosed.geometry);
            const auto frozen = partition.frozen.size() / 3;
            if (partition.safe.corners.empty()) {
                reason = "input_topology_requires_repair";
            } else if (target >= source_faces) {
                reason = "already_at_target";
            } else {
                const std::array ratios{settings.ratio, (settings.ratio + 1) * 0.5,
                    1 - (1 - settings.ratio) * 0.25, 1 - (1 - settings.ratio) * 0.06,
                    1 - (1 - settings.ratio) * 0.02};
                std::size_t previous_target = 0;
                std::size_t best_count = source_faces;
                const bool protect_folds = !primitive.attribute("NORMAL");
                for (const double ratio : ratios) {
                    const auto attempt_target = target_for(source_faces, ratio);
                    if (attempt_target == previous_target ||
                        (best_count < source_faces && attempt_target >= best_count)) continue;
                    previous_target = attempt_target;
                    const auto safe_target = attempt_target > frozen ? attempt_target - frozen : 1;
                    std::vector<Index> adaptive_locks;
                    for (unsigned strategy = 0; strategy < 3; ++strategy) {
                        check_cancel(cancel);
                        const SimplificationTuning tuning{adaptive_locks, strategy != 0 && protect_folds, strategy == 2};
                        auto candidate = backend.simplify(partition.safe, safe_target,
                            static_cast<float>(settings.limits.maximum), tuning);
                        candidate.primitive.corners.insert(candidate.primitive.corners.end(),
                            partition.frozen.begin(), partition.frozen.end());
                        const auto count = candidate.primitive.corners.size() / 3;
                        Json record = {{"target_triangles", attempt_target}, {"triangles", count},
                            {"strategy", strategy == 0 ? "attribute_default" : strategy == 1
                                ? "selective_topology_locks" : "selective_locks_regularize_light"},
                            {"locks", locks_json(candidate.locks)},
                            {"meshoptimizer_estimate_over_diagonal", candidate.estimated_error}};
                        if (count >= source_faces) {
                            record["status"] = "no_reduction";
                            reason = "protected_geometry_or_error_limit";
                            log.push_back(std::move(record));
                            break;
                        }
                        auto quality = compare(primitive, candidate.primitive, settings.limits);
                        if (quality.violations.empty()) {
                            const auto topology = analyze(candidate.primitive);
                            if (topology.bow_ties.size() > diagnosed.bow_ties.size()) {
                                quality.violations.emplace_back("disconnected_vertex_fans_added");
                            }
                            if (topology.edge_components != diagnosed.edge_components) {
                                quality.violations.emplace_back("edge_connected_component_count_changed");
                            }
                            if (topology.coincident_faces > diagnosed.coincident_faces) {
                                quality.violations.emplace_back("coincident_faces_added");
                            }
                        }
                        record["status"] = quality.violations.empty() ? "accepted" : "rejected";
                        record["quality"] = metrics_json(quality, settings.limits);
                        log.push_back(std::move(record));
                        if (quality.violations.empty()) {
                            if (count < best_count) {
                                level.scene.meshes[i].primitives[j] = std::move(candidate.primitive);
                                best_count = count;
                            }
                            accepted = true;
                            reason = "passed_independent_checks";
                            if (count <= attempt_target || strategy == 2) break;
                            continue;
                        }
                        auto flagged = new_defect_neighborhood(primitive, candidate.primitive);
                        if (strategy == 0 && flagged.empty()) {
                            if (!protect_folds) break;
                        }
                        std::vector<Index> combined;
                        std::ranges::set_union(adaptive_locks, flagged, std::back_inserter(combined));
                        adaptive_locks = std::move(combined);
                    }
                    if (accepted) break;
                }
            }
            level.primitives.push_back({{"mesh", i}, {"primitive", j}, {"input_triangles", source_faces},
                {"target_triangles", target}, {"status", accepted ? "accepted" : "source_retained"},
                {"reason", reason}, {"input_faces_frozen_for_topology", frozen}, {"attempts", std::move(log)}});
        }
    }
    return level;
}

int optimize(const Arguments& args, Events& events) {
    args.allow({"--out", "--levels", "--preset", "--ratio", "--events", "--cancel-file"});
    if (args.positional.size() != 1 || args.get("--out").empty()) {
        throw InputError("usage: assetopt optimize input.glb --out new_directory [--levels 1|2|3|4] [--preset quality]");
    }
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
    const auto asset = read_glb(input);
    const auto before = measure(asset.scene);
    const double input_ms = milliseconds(start);
    events.send("progress", {{"stage", "P02"}, {"job_fraction", 0.04}});
    auto repair = repair_scene(asset.scene, cancel);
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
    const double repair_ms = milliseconds(start) - input_ms;
    events.send("backend_selected", {{"stage", "P06"}, {"job_fraction", 0.18}, {"backend", backend.name()},
                                      {"device", "CPU"}, {"reason", "CPU baseline"}});
    auto accepted_lods = Json::array();
    auto candidates = Json::array();
    auto warnings = Json::array();
    auto validation = Json::array();
    std::size_t previous = repaired.geometry.triangles;
    bool all_targets_met = !repair.has_remaining_defects;
    if (repair.has_remaining_defects) warnings.push_back({{"code", "INPUT_TOPOLOGY_UNREPAIRED"}});
    for (unsigned id = 0; id < count; ++id) {
        check_cancel(cancel);
        const auto lod_start = Clock::now();
        auto settings = levels[id];
        if (override_ratio) settings.ratio = *override_ratio;
        events.send("progress", {{"stage", "P06"}, {"lod", id}, {"job_fraction", 0.18 + 0.8 * id / count}});
        auto candidate = build_level(repair.scene, settings, backend, cancel);
        const auto after = measure(candidate.scene);
        const auto world_delta = world_bounds_delta(before.world_bounds, after.world_bounds);
        const auto triangles = after.geometry.triangles;
        const auto from_triangles = before.geometry.triangles;
        const bool reduced = triangles < previous;
        const bool within_bounds = world_delta <= settings.limits.maximum;
        const auto label = "LOD" + std::to_string(id);
        Json record = {{"lod", id}, {"target_triangles", candidate.target}, {"target_ratio", settings.ratio},
                       {"metrics", stats_json(after)}, {"triangle_reduction_fraction", 1.0 - double(triangles) / from_triangles},
                       {"world_bounds_delta_over_diagonal", world_delta},
                       {"primitives", std::move(candidate.primitives)}};
        if (reduced && within_bounds) {
            check_cancel(cancel);
            events.send("progress", {{"stage", "P14"}, {"lod", id}, {"job_fraction", 0.18 + 0.8 * (id + 0.75) / count}});
            const auto file = label + ".glb";
            write_glb(asset, candidate.scene, package / file);
            const auto decoded = read_glb(package / file);
            if (!equivalent_geometry(candidate.scene, decoded.scene) || !equivalent_payload(asset, decoded)) {
                throw std::runtime_error("export roundtrip changed an attribute, material, image or transform");
            }
            const bool target_met = triangles <= candidate.target;
            if (!target_met) {
                all_targets_met = false;
                warnings.push_back({{"lod", id}, {"code", "LOD_BUDGET_UNMET"}});
            }
            record["status"] = "accepted";
            record["target_met"] = target_met;
            accepted_lods.push_back({{"lod", id}, {"file", file}, {"triangles", triangles},
                {"bytes", fs::file_size(package / file)}, {"target_met", target_met}, {"fallback", false}});
            validation.push_back({{"lod", id}, {"geometry_and_corner_streams", "matched"},
                {"scene_transforms_materials_embedded_images", "matched"}, {"decoder", "cgltf"}});
            previous = triangles;
        } else {
            all_targets_met = false;
            record["status"] = "skipped";
            const auto reason = within_bounds ? "NO_DISTINCT_REDUCTION" : "WORLD_BOUNDS_LIMIT";
            record["reason"] = reason;
            warnings.push_back({{"lod", id}, {"code", reason}});
            if (id == 0 && !repair.has_remaining_defects) {
                fs::copy_file(package / "source_repaired.glb", package / "LOD0.glb");
                accepted_lods.push_back({{"lod", 0}, {"file", "LOD0.glb"}, {"triangles", previous},
                    {"bytes", fs::file_size(package / "LOD0.glb")}, {"target_met", false},
                    {"fallback", true}});
                validation.push_back({{"lod", 0}, {"decoder", "cgltf"}, {"reference_roundtrip", "matched"}});
                record["status"] = "fallback";
                record["metrics"] = stats_json(repaired);
                record["triangle_reduction_fraction"] = 1.0 - double(repaired.geometry.triangles) / from_triangles;
                warnings.push_back({{"lod", 0}, {"code", "LOD0_REFERENCE_FALLBACK"}});
            }
        }
        record["duration_ms"] = milliseconds(lod_start);
        candidates.push_back(std::move(record));
        if (id == 0 && accepted_lods.empty()) break;
    }
    const bool failed = accepted_lods.empty();
    const char* status = failed ? "failed" : all_targets_met ? "success" : "partial";
    auto errors = Json::array();
    if (failed) errors.push_back({{"code", "NO_VALID_LOD0"}, {"message", "No compatible LOD0 passed validation"}});
    const Json report = {
        {"schema_version", "1.0"}, {"status", status}, {"input", {{"file", utf8(input.filename())},
            {"bytes", fs::file_size(input)}, {"metrics", stats_json(before)}, {"pivots", pivots_json(asset.scene)}}},
        {"classification", "static_glb"}, {"resolved_config", {{"preset", "quality"}, {"levels", count}}},
        {"execution_environment", environment()}, {"compute_plan", {{"simplification", backend.name()},
            {"quality", "cpu/bidirectional_sampling"}}},
        {"analysis", {{"original", std::move(repair.before)}, {"repaired", std::move(repair.after)}}},
        {"repair", {{"metrics", stats_json(repaired)}, {"actions", std::move(repair.actions)},
            {"source_original", "source_original.glb"}, {"source_repaired", "source_repaired.glb"},
            {"mapping", "mapping.json"}, {"mask", "repair_mask.json"}}},
        {"quality", {{"distance", "bidirectional deterministic point-to-triangle sampling in primitive local coordinates"},
            {"normal", "sampled shading normals, or geometric normals when absent"},
            {"visual", nullptr}, {"visual_reason", "run the optional headless visual QA tool for rendered comparisons"}}},
        {"lod_candidates", std::move(candidates)}, {"accepted_lods", accepted_lods},
        {"export_validation", std::move(validation)}, {"warnings", std::move(warnings)}, {"errors", std::move(errors)},
        {"performance", {{"input_ms", input_ms}, {"analyze_and_repair_ms", repair_ms}, {"total_before_publish_ms", milliseconds(start)}}},
        {"resource_accounting", resources()}
    };
    const Json manifest = {{"schema_version", "1.0"}, {"status", status}, {"report", "report.json"},
        {"coordinate_frame", {{"up", "Y"}, {"handedness", "right"}, {"unit_scale_m", 1}}},
        {"lods", accepted_lods}};
    write_json(package / "report.json", report);
    write_json(package / "manifest.json", manifest);
    check_cancel(cancel);
    transaction.publish(package);
    const auto published = utf8(output / "manifest.json");
    if (events.enabled()) {
        Json fields = {{"status", status}, {"job_fraction", 1.0}, {"manifest", published}};
        if (failed) fields.update({{"code", "NO_VALID_LOD0"}, {"message", "No compatible LOD0 passed validation"}});
        events.send("finished", std::move(fields));
    }
    else emit({{"status", status}, {"manifest", published}, {"accepted_lods", accepted_lods.size()}});
    return failed ? 4 : all_targets_met ? 0 : 2;
}

int resolve_manifest(const fs::path& path) {
    const auto manifest = read_json(path);
    if (manifest.at("schema_version") != "1.0" || manifest.at("report") != "report.json" ||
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
    if (report.at("accepted_lods") != lods || report.at("status") != manifest.at("status")) {
        throw InputError("report does not match manifest");
    }
    int previous_id = -1;
    std::size_t previous_count = std::numeric_limits<std::size_t>::max();
    for (const auto& lod : lods) {
        const int id = lod.at("lod").get<int>();
        if (id <= previous_id || id > 3) throw InputError("invalid LOD number or order");
        const std::string expected = "LOD" + std::to_string(id) + ".glb";
        if (lod.at("file") != expected) throw InputError("invalid manifest filename");
        const auto file = path.parent_path() / expected;
        const auto stats = measure(read_glb(file).scene);
        if (stats.geometry.triangles >= previous_count || stats.geometry.triangles != lod.at("triangles") ||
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
            emit({{"execution_environment", environment()}, {"backend", cpu_backend().name()},
                  {"formats", {"glb"}}, {"glb_input_extensions", {"KHR_mesh_quantization", "KHR_texture_transform", "EXT_texture_webp"}},
                  {"max_lods", 4}, {"gpu_backends", Json::array()},
                  {"worker_events", "jsonl"}, {"visual_qa", false}});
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
        } else if (command == "roundtrip") {
            args.allow({"--out"});
            if (args.positional.size() != 1 || args.get("--out").empty()) throw InputError("roundtrip expects input and --out");
            roundtrip(path_from_utf8(args.positional[0]), path_from_utf8(args.get("--out")));
        } else if (command == "quality") {
            args.allow({});
            if (args.positional.size() != 2) throw InputError("quality expects source and candidate GLB paths");
            compare_paths(args.positional[0], args.positional[1]);
        } else if (command == "--help") {
            std::cout << "assetopt <version|capabilities|inspect|validate|roundtrip|optimize|quality>\n";
        } else {
            throw InputError("unknown command: " + command);
        }
        return 0;
    } catch (const std::exception& error) {
        const bool cancelled = dynamic_cast<const Cancelled*>(&error) != nullptr;
        const bool invalid = dynamic_cast<const InputError*>(&error) != nullptr ||
                             dynamic_cast<const Json::exception*>(&error) != nullptr;
        const char* status = cancelled ? "cancelled" : "failed";
        const char* code = cancelled ? "CANCELLED" : invalid ? "INVALID_OR_UNSUPPORTED_INPUT" : "PROCESSING_ERROR";
        events.send("finished", {{"status", status}, {"code", code}, {"message", error.what()}});
        std::cerr << code << ": " << error.what() << '\n';
        return cancelled ? 130 : invalid ? 3 : 4;
    }
}

}
