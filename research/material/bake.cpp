#include "linear_maps.hpp"
#include "lattice.hpp"
#include "material.hpp"
#include "xatlas.h"
#include <memory>
#if defined(_WIN32)
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <psapi.h>
#else
#include <sys/resource.h>
#endif
#include <bit>

namespace material {
namespace fs = std::filesystem;
struct Budget {
    fs::path cancel;
    Clock::time_point start;
    int timeout_ms;
    int memory_mib;
    bool within_memory() const {
        const long long cap = static_cast<long long>(memory_mib) * 1024 * 1024;
#if defined(_WIN32)
        PROCESS_MEMORY_COUNTERS usage{};
        return GetProcessMemoryInfo(GetCurrentProcess(), &usage, sizeof(usage)) &&
               usage.PeakWorkingSetSize < static_cast<SIZE_T>(cap);
#else
        struct rusage usage{};
#if defined(__APPLE__)
        constexpr long long unit = 1;
#else
        constexpr long long unit = 1024;
#endif
        return getrusage(RUSAGE_SELF, &usage) == 0 && usage.ru_maxrss * unit < cap;
#endif
    }
    bool active() const { return ms(start) < timeout_ms && !fs::exists(cancel) && within_memory(); }
    void check() const {
        need(within_memory(), "process_memory_budget");
        need(!fs::exists(cancel), "cancelled");
        need(ms(start) < timeout_ms, "time_budget");
    }
};
struct Layout {
    std::vector<UV> uv;
    std::vector<int> charts;
    int count = 0;
    double chart_ms = 0, pack_ms = 0;
};
static double edge(UV a, UV b) { return a.x() * b.y() - a.y() * b.x(); }
static Layout layout(Primitive &p, bool unwrap, int n, Budget &budget, int pack_padding = 3) {
    Layout l;
    auto *uv0 = p.attribute("TEXCOORD_0");
    need(uv0, "target_uv0_missing");
    if (!unwrap) {
        std::vector<int> parent(p.corners.size() / 3);
        std::iota(parent.begin(), parent.end(), 0);
        auto root = [&](int a) {
            while (parent[a] != a) {
                parent[a] = parent[parent[a]];
                a = parent[a];
            }
            return a;
        };
        std::map<std::pair<Index, Index>, int> edges;
        for (size_t i = 0; i < p.corners.size(); ++i) {
            auto w = p.corners[i].wedge, v = p.corners[i / 3 * 3 + (i + 1) % 3].wedge;
            auto t = uv0->values[w];
            l.uv.emplace_back(t[0], t[1]);
            auto [it, fresh] = edges.emplace(std::minmax(w, v), i / 3);
            if (!fresh)
                parent[root(int(i / 3))] = root(it->second);
        }
        std::map<int, int> ids;
        for (int i = 0; i < int(parent.size()); ++i) {
            auto it = ids.emplace(root(i), int(ids.size())).first;
            l.charts.push_back(it->second);
        }
        l.count = int(ids.size());
        return l;
    }
    std::unique_ptr<xatlas::Atlas, decltype(&xatlas::Destroy)> a(xatlas::Create(), xatlas::Destroy);
    xatlas::SetProgressCallback(
        a.get(),
        [](xatlas::ProgressCategory, int, void *ctx) { return static_cast<Budget *>(ctx)->active(); },
        &budget);
    std::vector<Vec3> pos(p.wedge_count);
    std::vector<unsigned> ix;
    for (auto c : p.corners) {
        pos[c.wedge] = p.positions[c.vertex];
        ix.push_back(c.wedge);
    }
    xatlas::MeshDecl decl{};
    decl.vertexCount = pos.size();
    decl.vertexPositionData = pos.data();
    decl.vertexPositionStride = sizeof(Vec3);
    auto source_charts = layout(p, false, n, budget).charts;
    std::vector<uint32_t> boundaries(source_charts.begin(), source_charts.end());
    decl.faceMaterialData = boundaries.data();
    decl.indexCount = ix.size();
    decl.indexData = ix.data();
    decl.indexFormat = xatlas::IndexFormat::UInt32;
    need(xatlas::AddMesh(a.get(), decl) == xatlas::AddMeshError::Success, "xatlas_add");
    auto t = Clock::now();
    xatlas::ComputeCharts(a.get());
    budget.check();
    l.chart_ms = ms(t);
    xatlas::PackOptions options{};
    options.resolution = n;
    options.padding = pack_padding;
    options.bruteForce = true;
    t = Clock::now();
    xatlas::PackCharts(a.get(), options);
    budget.check();
    l.pack_ms = ms(t);
    need(a->meshCount == 1 && a->atlasCount == 1 && a->width && a->height, "xatlas_pages");
    auto &m = a->meshes[0];
    need(m.indexCount == ix.size(), "xatlas_faces");
    auto attributes = p.attributes;
    for (auto &s : attributes)
        s.values.resize(m.vertexCount);
    for (unsigned j = 0; j < m.vertexCount; ++j) {
        auto v = m.vertexArray[j];
        need(v.xref < p.wedge_count && v.chartIndex >= 0, "invalid_xref");
        for (size_t k = 0; k < attributes.size(); ++k) {
            auto &s = attributes[k];
            s.values[j] = p.attributes[k].values[v.xref];
            if (s.semantic == "TEXCOORD_0")
                s.values[j] = {v.uv[0] / a->width, v.uv[1] / a->height, 0, 0};
        }
    }
    for (size_t j = 0; j < ix.size(); ++j) {
        unsigned w = m.indexArray[j];
        auto v = m.vertexArray[w];
        need(v.xref == ix[j], "xatlas_corner_order");
        p.corners[j].wedge = w;
        l.uv.emplace_back(float(v.uv[0] / a->width), float(v.uv[1] / a->height));
        if (j % 3 == 0)
            l.charts.push_back(v.chartIndex);
        else
            need(l.charts.back() == v.chartIndex, "mixed_chart");
    }
    p.wedge_count = m.vertexCount;
    p.attributes = std::move(attributes);
    l.count = m.chartCount;
    return l;
}
struct Pixel {
    int32_t target = -1, source = -1, chart = -1,
            state = 0; // outside, exact, projected, ambiguous, unmapped, padding, overlap
    float tb = 0, tc = 0, sb = 0, sc = 0, distance = 0, dot = 0;
    int32_t alternatives = 0, reason = 0, first_hypothesis = -1, other_hypothesis = -1;
};
static_assert(sizeof(Pixel) == 56 && std::endian::native == std::endian::little);
static bool included(UV a, UV b, double e) {
    UV d = b - a;
    return e > 0 || (e == 0 && (d.y() > 0 || (d.y() == 0 && d.x() < 0)));
}
static void store(J data, const fs::path &path) {
    std::ofstream f(path);
    f.exceptions(std::ios::badbit | std::ios::failbit);
    f << data.dump(1);
}
bool bake(const fs::path &src, const fs::path &dst, const fs::path &dir, const J &plan) {
    Budget budget{plan.contains("cancel_file") ? fs::path(plan.at("cancel_file").get<std::string>())
                                               : dir / "cancel",
                  Clock::now(), plan.value("timeout_ms", 60000), plan.value("memory_mib", 512)};
    need(budget.timeout_ms > 0 && budget.timeout_ms <= 60000 && budget.memory_mib > 0 &&
             budget.memory_mib <= 512,
         "invalid_resource_budget");
    budget.check();
    auto sha = sha256_file(src), revision = sha256_file(dst);
    need(sha == plan.at("source_sha").get<std::string>() &&
             revision == plan.at("target_sha").get<std::string>(),
         "stale_mapping");
    int n = plan.at("size");
    const bool density = plan.value("density_study", false);
    need(n == 32 || n == 64 || n == 128 || n == 256 || n == 512 || (density && (n == 1024 || n == 2048)),
         "atlas_limit");
    const int layout_size = density ? plan.value("layout_size", n) : n;
    const int pad = density ? plan.value("padding_radius", 3) : 3;
    const int pack_pad = density ? plan.value("pack_padding", 3) : 3;
    need(layout_size >= 32 && layout_size <= n && (layout_size & (layout_size - 1)) == 0, "layout_size");
    need(pad >= 1 && pad <= 6 && pack_pad >= 1 && pack_pad <= 6, "padding_limit");
    if (density && n > 512)
        need(144ull * 1024 * 1024 + 80ull * n * n <= size_t(budget.memory_mib) * 1024 * 1024,
             "atlas_memory_preflight");
    const bool linear_pbr = plan.value("linear_pbr", false);
    need(!linear_pbr || n <= 128, "linear_atlas_limit");
    const bool lattice = density && plan.at("strategy") == "lattice";
    need(!lattice || (sha == revision && !linear_pbr), "lattice_requires_exact_source");
    bool unwrap = plan.at("strategy") == "new" || lattice;
    need(unwrap || plan.at("strategy") == "reuse", "unsupported_plan");
    need(fs::file_size(src) < 32 * 1024 * 1024 && fs::file_size(dst) < 32 * 1024 * 1024, "glb_limit");
    auto tick = Clock::now();
    auto original = read_glb(src), out = read_glb(dst);
    const double input_decode_ms = ms(tick);
    if (n > 128)
        need(out.scene.meshes.size() == 1 && out.scene.meshes[0].primitives.size() == 1,
             "large_atlas_single_primitive");
    tick = Clock::now();
    Source index(original.scene);
    const double source_ms = ms(tick);
    Source target(out.scene);
    const double build_ms = ms(tick);
    J report = {{"source_sha", sha},
                {"target_sha", revision},
                {"index_ms", build_ms},
                {"source_index_ms", source_ms},
                {"input_decode_ms", input_decode_ms},
                {"size", n},
                {"accepted_mapping", true},
                {"primitives", J::array()}};
    J keys = J::array(), target_keys = J::array();
    for (const auto &f : index.faces)
        keys.push_back(f.key(sha));
    for (const auto &f : target.faces)
        target_keys.push_back(f.key(revision));
    store({{"source", keys}, {"target", target_keys}}, dir / "keys.json");
    std::set<int> used_mats;
    int primitive_no = 0;
    auto &doc = out.document;
    need(original.document.value("materials", J::array()) == doc.value("materials", J::array()),
         "incompatible_material_metadata");
    // A material index is scoped to its document. Authorize transfer only between
    // snapshots carrying the same source bindings and embedded image payloads.
    need(original.document.value("textures", J::array()) == doc.value("textures", J::array()) &&
             original.document.value("samplers", J::array()) == doc.value("samplers", J::array()) &&
             original.images == out.images,
         "incompatible_texture_resources");
    for (size_t i = 0; i < original.images.size(); ++i)
        need(original.document.at("images").at(i).at("mimeType") == doc.at("images").at(i).at("mimeType"),
             "incompatible_texture_resources");
    for (int mi = 0; mi < int(out.scene.meshes.size()); ++mi)
        for (int pi = 0; pi < int(out.scene.meshes[mi].primitives.size()); ++pi) {
            budget.check();
            need(++primitive_no <= 8, "primitive_limit");
            auto &pr = out.scene.meshes[mi].primitives[pi];
            need(!unwrap || !pr.attribute("TANGENT"), "new_uv_requires_tangent_regeneration");
            int mat = pr.material;
            need(used_mats.insert(mat).second, "shared_material_atlas_unsupported");
            std::vector<int> nodes;
            for (auto inst : out.scene.instances)
                if (int(inst.mesh) == mi)
                    nodes.push_back(int(inst.node));
            need(!nodes.empty() && (sha == revision || nodes.size() == 1), "projected_instances_unsupported");
            Paint texture = paint(original, mat, linear_pbr);
            LinearMaps linear_maps(original, mat, n, linear_pbr);
            auto before_wedges = pr.wedge_count;
            auto uv = layout(pr, unwrap && !lattice, layout_size, budget, pack_pad);
            LatticePlan grid_plan;
            if (lattice) {
                need(doc["materials"][mat].value("alphaMode", std::string("OPAQUE")) == "OPAQUE" &&
                         !pr.attribute("TANGENT") && nodes.size() == 1,
                     "lattice_material_or_instance");
                grid_plan = place_lattice_islands(pr, texture, n, uv.charts, [&] { budget.check(); });
                uv.uv = grid_plan.target_uv;
            }
            if (density)
                store(uv.charts, dir / ("p" + std::to_string(primitive_no - 1) + ".charts.json"));
            std::vector<Pixel> pixels(n * n);
            Image img{n, n, std::vector<unsigned char>(4 * n * n)};
            double ray_ms = 0, query_ms = 0, sample_ms = 0, encode_ms = 0, distortion_max = 1,
                   total_world = 0, total_uv = 0;
            int overlap = 0, degenerate = 0, subpixel = 0;
            std::map<std::string, int> reasons;
            std::vector<int> chart_hits(uv.count);
            std::vector<int> no_centers;
            bool tiled = false;
            auto start = Clock::now();
            for (size_t t = 0; t < pr.corners.size() / 3; ++t) {
                if (t % 32 == 0)
                    budget.check();
                int tid = target.lookup.at({nodes[0], mi, pi, int(t)});
                const auto &f = target.faces[tid];
                std::array<UV, 3> ab{uv.uv[t * 3] * n, uv.uv[t * 3 + 1] * n, uv.uv[t * 3 + 2] * n};
                std::array<int, 3> ord{0, 1, 2};
                double area = edge(ab[1] - ab[0], ab[2] - ab[0]);
                if (std::abs(area) < 1e-12) {
                    ++degenerate;
                    continue;
                }
                if (area < 0) {
                    std::swap(ab[1], ab[2]);
                    std::swap(ord[1], ord[2]);
                    area = -area;
                }
                total_uv += area / (2 * n * n);
                total_world += (f.p[1] - f.p[0]).cross(f.p[2] - f.p[0]).norm() / 2;
                Eigen::Matrix2d world, atlas;
                V axis = (f.p[1] - f.p[0]).normalized(),
                  side = (f.p[1] - f.p[0]).cross(f.p[2] - f.p[0]).normalized().cross(axis);
                for (int k = 0; k < 2; ++k) {
                    V d = f.p[k + 1] - f.p[0];
                    world.col(k) = UV(d.dot(axis), d.dot(side));
                    atlas.col(k) = uv.uv[3 * t + k + 1] - uv.uv[3 * t];
                }
                auto sv = (atlas * world.inverse()).jacobiSvd().singularValues();
                distortion_max = std::max(distortion_max, sv[0] / sv[1]);
                for (auto point : ab)
                    if (point.minCoeff() < -.00001 || point.maxCoeff() > n + .00001)
                        tiled = true;
                UV lo = ab[0].cwiseMin(ab[1]).cwiseMin(ab[2]), hi = ab[0].cwiseMax(ab[1]).cwiseMax(ab[2]);
                int count = 0;
                for (int y = std::max(0, int(std::ceil(lo.y() - .5)));
                     y <= std::min(n - 1, int(std::floor(hi.y() - .5))); ++y) {
                    if (n > 512 && y % 64 == 0)
                        budget.check();
                    for (int x = std::max(0, int(std::ceil(lo.x() - .5)));
                         x <= std::min(n - 1, int(std::floor(hi.x() - .5))); ++x) {
                        UV pt(x + .5, y + .5);
                        V w;
                        bool inside = true;
                        for (int j = 0; j < 3; ++j) {
                            UV a = ab[(j + 1) % 3], b = ab[(j + 2) % 3];
                            double e = edge(b - a, pt - a);
                            inside &= included(a, b, e);
                            w[ord[j]] = e / area;
                        }
                        if (!inside)
                            continue;
                        ++count;
                        auto &p = pixels[x + n * y];
                        if (p.state) {
                            p.state = 6;
                            ++overlap;
                            continue;
                        }
                        p.chart = uv.charts[t];
                        ++chart_hits.at(p.chart);
                        p.target = tid;
                        p.tb = w[1];
                        p.tc = w[2];
                        V point = w[0] * f.p[0] + w[1] * f.p[1] + w[2] * f.p[2];
                        Mapping mapping;
                        auto t0 = Clock::now();
                        if (sha == revision) {
                            int id = index.lookup.at({f.node, mi, pi, int(t)});
                            mapping = {"EXACT", "ordered_source_corners", {id, w, 0, false}, 1};
                        } else
                            mapping = index.map(f, point, plan.value("project", false), &ray_ms);
                        query_ms += ms(t0);
                        p.alternatives = mapping.alternatives;
                        p.first_hypothesis = mapping.hit.id;
                        p.other_hypothesis = mapping.other;
                        p.reason = reasons.emplace(mapping.reason, int(reasons.size() + 1)).first->second;
                        if (mapping.status == "AMBIGUOUS") {
                            p.state = 3;
                            continue;
                        }
                        if (mapping.status == "UNMAPPED") {
                            p.state = 4;
                            continue;
                        }
                        auto hit = mapping.hit;
                        p.state = sha == revision ? 1 : 2;
                        p.source = hit.id;
                        p.sb = hit.weights[1];
                        p.sc = hit.weights[2];
                        p.dot = index.faces[hit.id].normal.dot(f.normal);
                        p.distance = hit.distance;
                        t0 = Clock::now();
                        RGBA col = shade(original, index.faces[hit.id], hit.weights, texture);
                        if (linear_pbr)
                            linear_maps.sample_at(x + n * y, original, index.faces[hit.id], hit.weights);
                        sample_ms += ms(t0);
                        t0 = Clock::now();
                        for (int k = 0; k < 4; ++k)
                            img.bytes[4 * (x + n * y) + k] =
                                std::lround(255 * std::clamp(k == 3 ? col[k] : srgb(col[k]), 0., 1.));
                        encode_ms += ms(t0);
                    }
                }
                if (!count) {
                    ++subpixel;
                    no_centers.push_back(int(t));
                }
            }
            // Veto a projected discontinuity within a connected target chart.
            std::vector<unsigned char> uncertain(pixels.size());
            for (int y = 0; y < n; ++y) {
                if (y % 32 == 0)
                    budget.check();
                for (int x = 0; x < n; ++x) {
                    int i = x + n * y;
                    for (int j : {x + 1 < n ? i + 1 : -1, y + 1 < n ? i + n : -1}) {
                        if (j < 0 || pixels[i].state != 2 || pixels[j].state != 2 ||
                            pixels[i].chart != pixels[j].chart)
                            continue;
                        if (index.faces[pixels[i].source].component !=
                            index.faces[pixels[j].source].component) {
                            uncertain[i] = 1;
                            uncertain[j] = 1;
                            pixels[i].other_hypothesis = pixels[j].source;
                            pixels[j].other_hypothesis = pixels[i].source;
                        }
                    }
                }
            }
            for (int i = 0; i < n * n; ++i) {
                if (!uncertain[i])
                    continue;
                pixels[i].state = 3;
                linear_maps.clear_pixel(i);
                pixels[i].source = -1;
                pixels[i].reason =
                    reasons.emplace("adjacent_component_conflict", int(reasons.size() + 1)).first->second;
                std::fill_n(img.bytes.begin() + 4 * i, 4, 0);
            }
            double raster_ms = ms(start) - query_ms - sample_ms - encode_ms;
            tick = Clock::now();
            int padding_ties = 0;
            // Padding is never a donor. Preserve the original interior in-place, including unknowns.
            bool lattice_ok = true;
            J face_probes = J::array(), island_shifts = J::array();
            if (lattice) {
                // Each span contains precisely one chart owner established by the planner.
                // Fill only authenticated source-grid pixels. Unknown interior states are immutable.
                for (int id = 0; id < int(grid_plan.islands.size()); ++id) {
                    budget.check();
                    const auto &is = grid_plan.islands[id];
                    island_shifts.push_back({is.dx, is.dy});
                    for (const auto &r : is.runs)
                        for (int x = r.x0; x <= r.x1; ++x) {
                            int i = (r.y + is.dy) * n + x + is.dx;
                            auto &p = pixels[i];
                            if (p.state == 0) {
                                p.state = 5;
                                p.chart = id;
                            }
                            if ((p.state != 1 && p.state != 5) || p.chart != id) {
                                lattice_ok = false;
                                continue;
                            }
                            int j =
                                lattice_index(r.y, n, texture.wrapT) * n + lattice_index(x, n, texture.wrapS);
                            std::copy_n(texture.image.bytes.begin() + 4 * j, 4, img.bytes.begin() + 4 * i);
                        }
                }
                // For triangles with no raster centre, verify a real interior sample, its source
                // face and the decoded-linear bilinear value; never relabel it a centre hit.
                for (int t : no_centers) {
                    const V w = V::Constant(1. / 3);
                    const int fid = index.lookup.at({nodes[0], mi, pi, t});
                    RGBA expected = shade(original, index.faces[fid], w, texture), actual = RGBA::Zero();
                    UV q = (uv.uv[3 * t] + uv.uv[3 * t + 1] + uv.uv[3 * t + 2]) * (n / 3.) - UV(.5, .5);
                    int x = int(std::floor(q.x())), y = int(std::floor(q.y()));
                    bool known = true;
                    for (int dy = 0; dy <= 1; ++dy)
                        for (int dx = 0; dx <= 1; ++dx) {
                            int i = std::clamp(y + dy, 0, n - 1) * n + std::clamp(x + dx, 0, n - 1);
                            auto &p = pixels[i];
                            known &= p.chart == uv.charts[t] && (p.state == 1 || p.state == 5);
                            double a = q.x() - x, b = q.y() - y, weight = (dx ? a : 1 - a) * (dy ? b : 1 - b);
                            for (int k = 0; k < 4; ++k) {
                                double v = img.bytes[4 * i + k] / 255.;
                                actual[k] += weight * (k == 3 ? v : to_linear(v));
                            }
                        }
                    double error = (expected - actual).cwiseAbs().maxCoeff();
                    lattice_ok &= known && error <= 1. / 255.;
                    face_probes.push_back(
                        {{"face", t}, {"source", fid}, {"bary", vec(w)}, {"known", known}, {"error", error}});
                }
            } else
                for (int y = 0; y < n; ++y) {
                    if (y % 32 == 0)
                        budget.check();
                    for (int x = 0; x < n; ++x) {
                        auto &p = pixels[x + n * y];
                        if (p.state)
                            continue;
                        int best = pad * pad + 1, source = -1;
                        bool tie = false;
                        for (int dy = -pad; dy <= pad; ++dy)
                            for (int dx = -pad; dx <= pad; ++dx) {
                                int xx = x + dx, yy = y + dy, d = dx * dx + dy * dy;
                                if (xx < 0 || xx >= n || yy < 0 || yy >= n || d > pad * pad || d > best)
                                    continue;
                                int j = xx + n * yy;
                                const auto &other = pixels[j];
                                if (other.state != 1 && other.state != 2)
                                    continue;
                                if (d < best) {
                                    best = d;
                                    source = j;
                                    tie = false;
                                } else if (other.chart != pixels[source].chart)
                                    tie = true;
                            }
                        padding_ties += tie;
                        if (source >= 0 && !tie) {
                            p.state = 5;
                            linear_maps.copy_pixel(x + n * y, source);
                            p.chart = pixels[source].chart;
                            std::copy_n(img.bytes.begin() + 4 * source, 4,
                                        img.bytes.begin() + 4 * (x + n * y));
                        }
                    }
                }
            double padding_ms = ms(tick);
            std::array<int, 7> states{};
            for (const auto &p : pixels)
                ++states.at(p.state);
            bool ok = !tiled && !overlap && !degenerate && !states[3] && !states[4] &&
                      std::ranges::find(chart_hits, 0) == chart_hits.end();
            auto stem = "p" + std::to_string(primitive_no - 1);
            std::ofstream binary(dir / (stem + ".map"), std::ios::binary);
            binary.exceptions(std::ios::failbit | std::ios::badbit);
            binary.write(reinterpret_cast<const char *>(pixels.data()), pixels.size() * sizeof(Pixel));
            binary.close();
            auto bytes = png(img);
            std::ofstream tex(dir / (stem + ".png"), std::ios::binary);
            tex.exceptions(std::ios::failbit | std::ios::badbit);
            tex.write(reinterpret_cast<const char *>(bytes.data()), bytes.size());
            tex.close();
            report["primitives"].push_back({{"mesh", mi},
                                            {"primitive", pi},
                                            {"material", mat},
                                            {"stem", stem},
                                            {"states", states},
                                            {"reasons", reasons},
                                            {"chart_samples", chart_hits},
                                            {"chart_count", uv.count},
                                            {"utilization", double(states[1] + states[2]) / (n * n)},
                                            {"uv_area", total_uv},
                                            {"max_stretch_ratio", distortion_max},
                                            {"texels_per_world_unit", n * std::sqrt(total_uv / total_world)},
                                            {"overlap_samples", overlap},
                                            {"degenerate", degenerate},
                                            {"subpixel_faces", subpixel},
                                            {"tiled", tiled},
                                            {"padding_radius", 3},
                                            {"render_vertices_before", before_wedges},
                                            {"render_vertices_after", pr.wedge_count},
                                            {"chart_ms", uv.chart_ms},
                                            {"pack_ms", uv.pack_ms},
                                            {"raster_ms", raster_ms},
                                            {"correspondence_ms", query_ms},
                                            {"ray_ms_within_correspondence", ray_ms},
                                            {"cast_ms_including_sampling", sample_ms + encode_ms},
                                            {"encode_texels_ms", encode_ms},
                                            {"sample_ms", sample_ms},
                                            {"padding_ms", padding_ms},
                                            {"ok", ok}});
            if (density) {
                auto &stats = report["primitives"].back();
                stats["layout_size"] = layout_size;
                stats["pack_padding"] = pack_pad;
                stats["padding_radius"] = pad;
                stats["padding_conflicts"] = padding_ties;
                // A chart with some pixels does not prove that each face has a sample.
                if (lattice) {
                    stats["island_shifts"] = island_shifts;
                    stats["subpixel_source_probes"] = face_probes;
                    stats["lattice_ok"] = lattice_ok;
                }
                if ((subpixel > 0 && !lattice) || !lattice_ok)
                    ok = false;
                stats["ok"] = ok;
            }
            if (!ok)
                report["accepted_mapping"] = false;
            int image = int(out.images.size());
            out.images.push_back(std::move(bytes));
            doc["images"].push_back({{"mimeType", "image/png"}});
            int filter =
                doc["materials"][mat].value("alphaMode", std::string("")) == "MASK" && texture.nearest ? 9728
                                                                                                       : 9729;
            int samp = int(doc["samplers"].size());
            doc["samplers"].push_back(
                {{"wrapS", 33071}, {"wrapT", 33071}, {"magFilter", filter}, {"minFilter", filter}});
            int binding = int(doc["textures"].size());
            doc["textures"].push_back({{"source", image}, {"sampler", samp}});
            auto &pbr = doc["materials"][mat]["pbrMetallicRoughness"];
            pbr["baseColorFactor"] = {1, 1, 1, 1};
            pbr["baseColorTexture"] = {{"index", binding}, {"texCoord", 0}};
            if (linear_pbr)
                linear_maps.append(out, mat, samp);
            for (auto &a : pr.attributes)
                if (a.semantic == "COLOR_0")
                    for (auto &v : a.values)
                        v = {1, 1, 1, 1};
        }
    budget.check();
    need(sha == sha256_file(src) && revision == sha256_file(dst), "source_changed");
    if (report["accepted_mapping"] == true) {
        tick = Clock::now();
        write_glb(out, out.scene, dir / "candidate.glb");
        report["export_ms"] = ms(tick);
        tick = Clock::now();
        auto decoded = read_glb(dir / "candidate.glb");
        need(decoded.images == out.images && decoded.document.at("materials") == doc.at("materials"),
             "decoded_material_mismatch");
        report["decode_ms"] = ms(tick);
        report["candidate_sha"] = sha256_file(dir / "candidate.glb");
    }
    // An optional review artifact retains the transparent unknown texels. It has
    // its own name and digest and cannot enter the verified-candidate path.
    if (!report.at("accepted_mapping").get<bool>() && plan.value("diagnostic_export", false)) {
        const auto path = dir / "diagnostic-only.glb";
        tick = Clock::now();
        write_glb(out, out.scene, path);
        report["diagnostic_export_ms"] = ms(tick);
        report["diagnostic_sha"] = sha256_file(path);
    }
    budget.check();
    report["total_ms"] = ms(budget.start);
    store(report, dir / "cast.json");
    return report.at("accepted_mapping").get<bool>();
}
} // namespace material
