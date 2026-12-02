#include "assetopt/intersections.hpp"
#include "assetopt/replay_index.hpp"
#include "predicates.hpp"

#include <algorithm>
#include <cfenv>
#include <chrono>
#include <cmath>
#include <numeric>
#include <set>
#include <tuple>

namespace assetopt {
namespace {
using namespace predicate;
using Clock = std::chrono::steady_clock;
using Json = nlohmann::json;
using Triangle = std::array<Point, 3>;
using Vertices = std::array<Index, 3>;
using Signs = std::array<int, 3>;

struct Face {
    Triangle world, local;
    Bounds box;
    FaceAddress id;
    Vertices vertices;
    Index component;
    int world_axis, local_axis;
    bool invertible;
};
struct Node {
    Bounds box;
    std::size_t begin, end, left{}, right{};
};

double ms(Clock::time_point start) {
    return std::chrono::duration<double, std::milli>(Clock::now() - start).count();
}
int projection(const Triangle &t) {
    for (int k : {2, 0, 1})
        if (orient2(t[0], t[1], t[2], k))
            return k;
    return -1;
}
bool overlaps(const Bounds &a, const Bounds &b) {
    for (int i = 0; i < 3; ++i)
        if (a.min[i] > b.max[i] || b.min[i] > a.max[i])
            return false;
    return true;
}
Point local_point(Vec3 v) { return {{v[0], v[1], v[2]}, v, nullptr, true}; }
bool nonsingular(const Matrix &m) {
    return orient3(local_point({m[0], m[1], m[2]}), local_point({m[4], m[5], m[6]}),
                   local_point({m[8], m[9], m[10]}), local_point({})) != 0;
}
bool homogeneous(const Signs &s) { return s[0] != 0 && s[0] == s[1] && s[1] == s[2]; }
bool inside(const Signs &s) {
    return !(std::ranges::find(s, -1) != s.end() && std::ranges::find(s, 1) != s.end());
}
Signs projected_sides(const Triangle &t, const Point &p, int axis) {
    return {orient2(t[0], t[1], p, axis), orient2(t[1], t[2], p, axis), orient2(t[2], t[0], p, axis)};
}
enum class Hit { none, vertex, edge, point, boundary, proper, overlap, coincident };
constexpr std::array names{"disjoint",         "shared_vertex",       "shared_edge",      "point_contact",
                           "boundary_contact", "proper_intersection", "coplanar_overlap", "coincident_triangles"};
bool equal_point(const Point &a, const Point &b) {
    if (a.exact && b.exact)
        return a.value == b.value;
    return !compare(a, b, 0) && !compare(a, b, 1) && !compare(a, b, 2);
}

Hit classify(const Face &fa, const Face &fb) {
    const bool same_node = fa.id[0] == fb.id[0];
    const bool local = same_node && fa.invertible;
    const auto &a = local ? fa.local : fa.world;
    const auto &b = local ? fb.local : fb.world;
    const int ax = local ? fa.local_axis : fa.world_axis, bx = local ? fb.local_axis : fb.world_axis;
    unsigned shared = 0;
    if (same_node && fa.id[2] == fb.id[2])
        for (Index v : fa.vertices)
            shared += std::ranges::find(fb.vertices, v) != fb.vertices.end();
    const Hit simplex = shared >= 2 ? Hit::edge : shared ? Hit::vertex : Hit::none;
    const auto distances = [](const Triangle &t, const Triangle &p) -> Signs {
        return {orient3(t[0], t[1], t[2], p[0]), orient3(t[0], t[1], t[2], p[1]), orient3(t[0], t[1], t[2], p[2])};
    };
    const Signs da = distances(b, a);
    if (homogeneous(da))
        return Hit::none;
    std::set<std::pair<int, int>> edge_points;
    bool transverse = false;
    if (da == Signs{}) {
        if (shared == 2) {
            int ai = 0, bi = 0;
            while (std::ranges::find(fb.vertices, fa.vertices[ai]) != fb.vertices.end())
                ++ai;
            while (std::ranges::find(fa.vertices, fb.vertices[bi]) != fa.vertices.end())
                ++bi;
            if (equal_point(a[ai], b[bi]))
                return Hit::coincident;
            const auto &u = a[(ai + 1) % 3];
            const auto &v = a[(ai + 2) % 3];
            return orient2(u, v, a[ai], ax) == orient2(u, v, b[bi], ax) ? Hit::overlap : Hit::edge;
        }
        // Separating axes of two closed convex polygons. A supporting edge
        // with no strictly interior point of the other excludes positive area.
        bool positive = true;
        auto separated = [&](const Triangle &t, const Triangle &p) {
            const int winding = orient2(t[0], t[1], t[2], ax);
            for (int i = 0; i < 3; ++i) {
                int best = -1;
                for (const auto &q : p)
                    best = std::max(best, winding * orient2(t[i], t[(i + 1) % 3], q, ax));
                if (best < 0)
                    return true;
                positive &= best > 0;
            }
            return false;
        };
        if (separated(a, b) || separated(b, a))
            return Hit::none;
        if (positive) {
            const bool same = std::ranges::all_of(a, [&](const Point &p) {
                return std::ranges::any_of(b, [&](const Point &q) { return equal_point(p, q); });
            });
            return same ? Hit::coincident : Hit::overlap;
        }
    } else {
        if (shared == 2)
            return Hit::edge;
        const Signs db = distances(a, b);
        if (homogeneous(db))
            return Hit::none;
        // If a shared vertex is the entire plane slice on either triangle,
        // it is the only possible intersection.
        auto singleton = [](const Signs &s) { return std::ranges::count(s, 0) == 1 && inside(s); };
        if (shared == 1 && (singleton(da) || singleton(db)))
            return Hit::vertex;
        transverse = !inside(da) && !inside(db);
        auto crosses = [&](const Triangle &t, const Triangle &other, const Signs &d, bool reverse) {
            for (int i = 0; i < 3; ++i) {
                const int j = (i + 1) % 3;
                if (d[i] * d[j] >= 0)
                    continue;
                Signs side{};
                for (int k = 0; k < 3; ++k)
                    side[k] = orient3(t[i], t[j], other[k], other[(k + 1) % 3]);
                if (!inside(side))
                    continue;
                const auto zeros = std::ranges::count(side, 0);
                if (!zeros)
                    return true; // strict interior witness
                if (zeros == 1) {
                    const int k = int(std::ranges::find(side, 0) - side.begin());
                    edge_points.emplace(reverse ? k : i, reverse ? i : k);
                } // Two zeros identify an original vertex, counted below.
            }
            return false;
        };
        if (crosses(a, b, da, false) || crosses(b, a, db, true))
            return Hit::proper;
    }
    // Remaining contacts have endpoints among the original six vertices.
    const Point *first = nullptr;
    bool segment = false;
    auto endpoints = [&](const Triangle &t, const Triangle &other, int axis) {
        for (const auto &p : t) {
            if (orient3(other[0], other[1], other[2], p) || !inside(projected_sides(other, p, axis)))
                continue;
            if (first && !equal_point(*first, p))
                segment = true;
            first = &p;
        }
    };
    endpoints(a, b, bx);
    endpoints(b, a, ax);
    segment |= edge_points.size() > 1 || (!edge_points.empty() && first);
    if (segment)
        return shared == 2 ? Hit::edge : transverse ? Hit::proper : Hit::boundary;
    if (!edge_points.empty())
        return Hit::point;
    if (first)
        return simplex == Hit::vertex ? Hit::vertex : Hit::point;
    return Hit::none;
}

Vertices vertices(const Primitive &p, std::size_t f) {
    return {p.corners[3 * f].vertex, p.corners[3 * f + 1].vertex, p.corners[3 * f + 2].vertex};
}
std::array<Vec3, 3> shape(const Primitive &p, std::size_t f) {
    const auto v = vertices(p, f);
    std::array points{p.positions[v[0]], p.positions[v[1]], p.positions[v[2]]};
    std::ranges::sort(points);
    return points;
}
struct Limit {
    const char *reason;
};

class Scan {
  public:
    const SceneAsset &scene;
    const SceneAsset *reference;
    const IntersectionAnalysis *baseline;
    const FaceOrigins *origins;
    const std::function<void()> &checkpoint;
    IntersectionLimits limits;
    IntersectionAnalysis result;
    std::vector<Face> faces;
    std::vector<Node> nodes;
    std::vector<std::size_t> order;
    Clock::time_point start = Clock::now();
    double build_ms{}, narrow_ms{}, preparation_ms{};
    std::size_t pairs{}, tested{}, allowed{}, ambiguous{}, confirmed{}, inherited{}, novel{}, uncertain{},
        degenerates{}, visits{};
    std::map<std::string, std::size_t> types;
    std::vector<Bounds> finding_bounds;
    std::size_t inherited_simplex{}, unmatched{}, inherited_forbidden{}, inherited_semantic{};
    Json representatives = Json::object();
    Json details = Json::array();
    Scan(const SceneAsset &s, const SceneAsset *ref, const IntersectionAnalysis *base, const FaceOrigins *map,
         const std::function<void()> &cp, IntersectionLimits budget)
        : scene(s), reference(ref), baseline(base), origins(map), checkpoint(cp), limits(budget) {}
    void check() const {
        if (checkpoint)
            checkpoint();
        if (ms(start) > limits.seconds * 1000)
            throw Limit{"time_limit"};
    }
    // Only edge-connected faces form a surface component. Vertex coincidence
    // and separate node or primitive identities cannot join these sets.
    std::vector<Index> components(const Primitive &p) {
        std::vector<Index> parent(p.corners.size() / 3);
        std::iota(parent.begin(), parent.end(), Index{});
        auto root = [&](Index i) {
            while (i != parent[i]) {
                parent[i] = parent[parent[i]];
                i = parent[i];
            }
            return i;
        };
        std::unordered_map<Edge, Index, EdgeHash> owner;
        for (Index f = 0; f < parent.size(); ++f) {
            if (!(f % 1024))
                check();
            auto v = vertices(p, f);
            for (int k = 0; k < 3; ++k) {
                auto [a, b] = std::minmax(v[k], v[(k + 1) % 3]);
                if (a == b)
                    continue;
                auto [it, fresh] = owner.try_emplace(Edge{a, b}, f);
                if (!fresh)
                    parent[root(f)] = root(it->second);
            }
        }
        for (Index &v : parent)
            v = root(v);
        return parent;
    }
    void collect() {
        std::size_t count = 0;
        for (const auto &instance : scene.instances)
            for (const auto &p : scene.meshes.at(instance.mesh).primitives) {
                const auto n = p.corners.size() / 3;
                if (n > limits.faces - count)
                    throw Limit{"face_memory_limit"};
                count += n;
            }
        std::vector<bool> instanced(scene.meshes.size());
        for (const auto &instance : scene.instances)
            instanced.at(instance.mesh) = true;
        if (std::ranges::find(instanced, false) != instanced.end())
            throw Limit{"uninstanced_mesh_has_no_world_frame"};
        faces.reserve(count);
        for (const auto &instance : scene.instances) {
            const auto &parts = scene.meshes[instance.mesh].primitives;
            const bool invertible = nonsingular(instance.world);
            for (std::size_t j = 0; j < parts.size(); ++j) {
                const auto &p = parts[j];
                const auto groups = components(p);
                for (Index t = 0; t < groups.size(); ++t) {
                    if (!(t % 512))
                        check();
                    Face f{};
                    f.id = {instance.node, instance.mesh, j, t};
                    f.vertices = vertices(p, t);
                    f.component = groups[t];
                    f.invertible = invertible;
                    for (int k = 0; k < 3; ++k) {
                        auto pos = p.positions[f.vertices[k]];
                        f.local[k] = local_point(pos);
                        auto w = transform(pos, instance.world);
                        f.world[k] = w;
                        f.box.add(w.value);
                        if (!w.exact) {
                            // Outward enclosure of each affine sum of exact binary32 products.
                            XYZ lo{}, hi{};
                            for (int d = 0; d < 3; ++d) {
                                lo[d] = hi[d] = instance.world[12 + d];
                                for (int l = 0; l < 3; ++l) {
                                    double term = double(pos[l]) * instance.world[d + 4 * l];
                                    lo[d] = std::nextafter(lo[d] + term, -INFINITY);
                                    hi[d] = std::nextafter(hi[d] + term, INFINITY);
                                }
                            }
                            f.box.add(lo);
                            f.box.add(hi);
                        }
                    }
                    f.local_axis = projection(f.local);
                    f.world_axis = projection(f.world);
                    if (f.world_axis < 0) {
                        ++degenerates;
                        finding(f, f, "degenerate", "degenerate", false);
                    } else
                        faces.push_back(f);
                }
            }
        }
    }
    std::size_t build(std::size_t begin, std::size_t end) {
        check();
        Node n{{}, begin, end};
        for (auto i = begin; i < end; ++i) {
            const auto &b = faces[order[i]].box;
            n.box.add(b.min);
            n.box.add(b.max);
        }
        auto id = nodes.size();
        nodes.push_back(n);
        if (end - begin > 8) {
            int axis = 0;
            for (int d = 1; d < 3; ++d)
                if (n.box.max[d] - n.box.min[d] > n.box.max[axis] - n.box.min[axis])
                    axis = d;
            const auto mid = begin + (end - begin) / 2;
            std::nth_element(order.begin() + begin, order.begin() + mid, order.begin() + end, [&](auto a, auto b) {
                auto center = [&](auto i) { return faces[i].box.min[axis] + faces[i].box.max[axis]; };
                return std::pair{center(a), a} < std::pair{center(b), b};
            });
            const auto left = build(begin, mid), right = build(mid, end);
            nodes[id].left = left;
            nodes[id].right = right;
        }
        return id;
    }

    bool origin(FaceAddress &id) const {
        if (!origins || !reference)
            return false;
        Index f = origins->at(id[1]).at(id[2]).at(id[3]);
        if (f == no_origin)
            return false;
        const auto &src = reference->meshes.at(id[1]).primitives.at(id[2]);
        if (shape(src, f) != shape(scene.meshes[id[1]].primitives[id[2]], id[3]))
            return false;
        id[3] = f;
        return true;
    }
    bool existed(FacePair pair, const std::string &policy, const std::string &kind, bool &former_simplex) const {
        if (!baseline || !origin(pair[0]) || !origin(pair[1]))
            return false;
        std::ranges::sort(pair);
        const auto it = baseline->findings.find(pair);
        if (it != baseline->findings.end()) {
            if (it->second == policy + "/" + kind)
                return true;
            // Separating fans can reclassify an unchanged geometric overlap
            // as inter-component. A semantic contact becoming a self-crossing
            // must still be independently rejected.
            if (policy == "semantic_unknown" && it->second == "forbidden/" + kind)
                return true;
        }
        // P03 can split an authored bow-tie into two fans without moving
        // either face. Recover the original shared simplex by its lineage.
        if ((kind != "point_contact" && kind != "boundary_contact") || it != baseline->findings.end() ||
            pair[0][0] != pair[1][0] || pair[0][2] != pair[1][2])
            return false;
        const auto &p = reference->meshes[pair[0][1]].primitives[pair[0][2]];
        auto a = vertices(p, pair[0][3]), b = vertices(p, pair[1][3]);
        unsigned shared = 0;
        for (auto i : a)
            shared += std::ranges::find(b, i) != b.end();
        former_simplex = shared == (kind == "point_contact" ? 1u : 2u);
        return former_simplex;
    }
    void finding(const Face &a, const Face &b, const std::string &kind, const std::string &policy, bool semantic) {
        FacePair pair{a.id, b.id};
        std::ranges::sort(pair);
        if (result.findings.size() >= limits.findings)
            throw Limit{"finding_memory_limit"};
        bool former_simplex = false;
        const bool old = existed(pair, policy, kind, former_simplex);
        result.findings.emplace(pair, policy + "/" + kind);
        if (semantic)
            ++ambiguous;
        else if (kind != "degenerate")
            ++confirmed;
        auto bounds = a.box;
        for (int i = 0; i < 3; ++i) {
            bounds.min[i] = std::max(bounds.min[i], b.box.min[i]);
            bounds.max[i] = std::min(bounds.max[i], b.box.max[i]);
        }
        finding_bounds.push_back(bounds);
        result.coverage.bounds.add(bounds.min);
        result.coverage.bounds.add(bounds.max);
        bool proven_new = false;
        if (baseline) {
            if (old) {
                ++inherited;
                inherited_forbidden += policy == "forbidden" && !former_simplex;
                inherited_simplex += former_simplex;
                inherited_semantic += semantic;
            } else if (semantic)
                ++uncertain;
            else if (baseline->complete && !baseline->coverage.occupied(bounds)) {
                ++novel;
                proven_new = true;
            } else
                ++unmatched;
        }
        const std::string origin = !baseline        ? "source"
                                   : former_simplex ? "inherited_split_simplex"
                                   : old            ? "inherited"
                                   : proven_new     ? "spatially_new"
                                                    : "unmatched";
        const auto group = origin + "/" + policy;
        if (details.size() >= limits.details && representatives.contains(group))
            return;
        const bool reversed = a.id != pair[0];
        Json sample = {{"id", pair},
                       {"type", kind},
                       {"component_ids",
                        reversed ? std::array{b.component, a.component} : std::array{a.component, b.component}},
                       {"world_overlap_aabb", {bounds.min, bounds.max}},
                       {"policy", policy},
                       {"confidence", "exact_geometry"},
                       {"origin", origin},
                       {"resolution", "unresolved"},
                       {"reason", !baseline    ? "source_inventory"
                                  : old        ? "same_faces_and_geometry"
                                  : proven_new ? "outside_reference_finding_coverage"
                                               : "no_equivalent_reference_pair"}};
        if (!representatives.contains(group))
            representatives[group] = sample;
        if (details.size() < limits.details)
            details.push_back(std::move(sample));
    }
    void test(const Face &a, const Face &b) {
        if (!overlaps(a.box, b.box))
            return;
        if (++pairs > limits.pairs)
            throw Limit{"pair_limit"};
        const auto begin = Clock::now();
        const Hit hit = classify(a, b);
        narrow_ms += ms(begin);
        ++tested;
        ++types[names[static_cast<int>(hit)]];
        if (hit == Hit::none)
            return;
        if (hit == Hit::vertex || hit == Hit::edge) {
            ++allowed;
            return;
        }
        bool same = a.id[0] == b.id[0] && a.id[2] == b.id[2] && a.component == b.component;
        finding(a, b, names[static_cast<int>(hit)], same ? "forbidden" : "semantic_unknown", !same);
    }
    void visit(std::size_t i, std::size_t j) {
        if (!(visits++ % 256))
            check();
        const auto &a = nodes[i];
        const auto &b = nodes[j];
        if (!overlaps(a.box, b.box))
            return;
        if (!a.left && !b.left) {
            for (auto x = a.begin; x < a.end; ++x)
                for (auto y = i == j ? x + 1 : b.begin; y < b.end; ++y)
                    test(faces[order[x]], faces[order[y]]);
        } else if (i == j) {
            visit(a.left, a.left);
            visit(a.left, a.right);
            visit(a.right, a.right);
        } else if (a.left && (!b.left || a.end - a.begin >= b.end - b.begin)) {
            visit(a.left, j);
            visit(a.right, j);
        } else {
            visit(i, b.left);
            visit(i, b.right);
        }
    }
    IntersectionAnalysis run() {
        const char *reason = "complete";
        try {
            check();
            if (std::fegetround() != FE_TONEAREST)
                throw Limit{"ambiguous_numeric_environment"};
            collect();
            preparation_ms = ms(start);
            const auto then = Clock::now();
            order.resize(faces.size());
            std::iota(order.begin(), order.end(), 0u);
            if (!order.empty())
                build(0, order.size());
            build_ms = ms(then);
            if (!order.empty())
                visit(0, 0);
            for (std::size_t i = 0; i < finding_bounds.size(); ++i) {
                if (!(i % 256))
                    check();
                result.coverage.insert(finding_bounds[i]);
            }
            check();
            result.complete = true;
        } catch (const Limit &e) {
            reason = e.reason;
        }
        result.passed = result.complete &&
                        (!baseline || (baseline->complete && !novel && !uncertain && !unmatched && !degenerates));
        const auto total = ms(start);
        result.report = {{"complete", result.complete},
                         {"status", !result.complete ? "incomplete"
                                    : !baseline      ? "inventory"
                                    : result.passed  ? "passed"
                                                     : "rejected"},
                         {"stop_reason", reason},
                         {"triangles_indexed", faces.size()},
                         {"pair_tests", tested},
                         {"potential_pairs", pairs},
                         {"allowed_contacts", allowed},
                         {"confirmed", confirmed},
                         {"semantic_unknown", ambiguous},
                         {"degenerate_faces", degenerates},
                         {"new_forbidden", novel},
                         {"unmatched_forbidden", unmatched},
                         {"remaining_source_forbidden", inherited_forbidden},
                         {"inherited_semantic", inherited_semantic},
                         {"new_uncertain", uncertain},
                         {"inherited_findings", inherited},
                         {"types", types},
                         {"diagnostics_truncated", details.size() < result.findings.size()},
                         {"details", std::move(details)},
                         {"representatives", std::move(representatives)},
                         {"inherited_split_simplex", inherited_simplex},
                         {"numerically_ambiguous", std::string_view(reason) == "ambiguous_numeric_environment"},
                         {"address_fields", {"node_part", "mesh", "primitive", "face"}},
                         {"prepare_ms", preparation_ms},
                         {"build_ms", build_ms},
                         {"broad_ms", std::max(0., total - preparation_ms - build_ms - narrow_ms)},
                         {"narrow_ms", narrow_ms},
                         {"total_ms", total},
                         {"index_capacity_bytes", faces.capacity() * sizeof(Face) +
                                                      nodes.capacity() * sizeof(Node) +
                                                      order.capacity() * sizeof(std::size_t)}};
        return std::move(result);
    }
};
} // namespace

namespace {
struct Cells {
    std::array<int, 3> lower, upper;
    std::uint32_t mask;
};
Cells cells(const Bounds &domain, const Bounds &box) {
    Cells c{};
    for (int i = 0; i < 3; ++i) {
        const double width = domain.max[i] - domain.min[i];
        auto bin = [&](double x) {
            return width > 0 ? int(std::clamp((x - domain.min[i]) / width * 32, 0., 31.)) : 0;
        };
        c.lower[i] = bin(box.min[i]);
        c.upper[i] = bin(box.max[i]);
    }
    c.mask = (~std::uint32_t{} << c.lower[0]) & (~std::uint32_t{} >> (31 - c.upper[0]));
    return c;
}
} // namespace
bool invertible_instance(const Matrix &m) { return nonsingular(m); }

LocalContact local_contact(const std::vector<Vec3> &positions, FaceVertices a, FaceVertices b,
                           bool same_component) {
    const auto make = [&](FaceVertices ids) {
        Face face{};
        face.vertices = ids;
        face.invertible = true;
        for (int k = 0; k < 3; ++k)
            face.local[k] = local_point(positions.at(ids[k]));
        face.local_axis = projection(face.local);
        return face;
    };
    const auto left = make(a), right = make(b);
    if (left.local_axis < 0 || right.local_axis < 0)
        return LocalContact::degenerate;
    const auto hit = classify(left, right);
    if (hit == Hit::none || hit == Hit::edge || hit == Hit::vertex)
        return LocalContact::allowed;
    return same_component ? LocalContact::forbidden : LocalContact::uncertain;
}
bool FindingCoverage::occupied(const Bounds &box) const {
    if (!overlaps(bounds, box))
        return false;
    const auto c = cells(bounds, box);
    for (int z = c.lower[2]; z <= c.upper[2]; ++z)
        for (int y = c.lower[1]; y <= c.upper[1]; ++y)
            if (rows[z * 32 + y] & c.mask)
                return true;
    return false;
}
void FindingCoverage::insert(const Bounds &box) {
    const auto c = cells(bounds, box);
    for (int z = c.lower[2]; z <= c.upper[2]; ++z)
        for (int y = c.lower[1]; y <= c.upper[1]; ++y)
            rows[z * 32 + y] |= c.mask;
}
FaceOrigins intersection_origins(const SceneAsset &src, const SceneAsset &dst, bool same_vertices) {
    FaceOrigins maps(dst.meshes.size());
    for (std::size_t m = 0; m < dst.meshes.size(); ++m) {
        maps[m].resize(dst.meshes[m].primitives.size());
        for (std::size_t j = 0; j < maps[m].size(); ++j) {
            auto &out = maps[m][j];
            const auto &p = dst.meshes[m].primitives[j];
            out.resize(p.corners.size() / 3, no_origin);
            if (m >= src.meshes.size() || j >= src.meshes[m].primitives.size())
                continue;
            const auto &ref = src.meshes[m].primitives[j];
            if (&src == &dst) {
                std::iota(out.begin(), out.end(), Index{});
                continue;
            }
            using Key = std::pair<Vertices, std::array<Vec3, 3>>;
            auto key = [&](const Primitive &mesh, std::size_t f) {
                auto ids = same_vertices ? vertices(mesh, f) : Vertices{};
                std::ranges::sort(ids);
                return Key{ids, shape(mesh, f)};
            };
            std::map<Key, Index> lookup;
            for (Index f = 0; f < ref.corners.size() / 3; ++f) {
                auto [it, added] = lookup.emplace(key(ref, f), f);
                if (!added)
                    it->second = no_origin;
            }
            std::vector<Index> seen(ref.corners.size() / 3, no_origin);
            for (Index f = 0; f < out.size(); ++f) {
                const auto it = lookup.find(key(p, f));
                if (it == lookup.end() || it->second == no_origin)
                    continue;
                auto &previous = seen[it->second];
                if (previous == no_origin) {
                    previous = f;
                    out[f] = it->second;
                } else
                    out[previous] = no_origin;
            }
        }
    }
    return maps;
}
IntersectionAnalysis intersections(const SceneAsset &scene, const SceneAsset *ref,
                                   const IntersectionAnalysis *base, const FaceOrigins *origins,
                                   const std::function<void()> &checkpoint, IntersectionLimits limits) {
    if (bool(ref) != bool(base) || bool(ref) != bool(origins))
        throw InputError("incomplete intersection provenance context");
    if (ref) {
        if (scene.instances.size() != ref->instances.size())
            throw InputError("intersection instance layout changed");
        for (std::size_t i = 0; i < scene.instances.size(); ++i) {
            const auto &a = scene.instances[i];
            const auto &b = ref->instances[i];
            if (a.node != b.node || a.mesh != b.mesh || a.world != b.world)
                throw InputError("intersection frame changed");
        }
    }
    return Scan{scene, ref, base, origins, checkpoint, limits}.run();
}
} // namespace assetopt
