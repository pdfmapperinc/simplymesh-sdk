// Offline study: stable component IDs are scoped to one immutable input and
// instance.
#include "assetopt/backend.hpp"
#include "assetopt/glb.hpp"
#include "assetopt/intersections.hpp"
#include "assetopt/quality.hpp"
#include "assetopt/topology.hpp"
#include "placement_kernel.hpp"
#include <algorithm>
#include <cmath>
#include <filesystem>
#include <iostream>
#include <map>
#include <numeric>
#include <optional>
#include <set>

using namespace assetopt;
using Json = nlohmann::json;
using D3 = std::array<double, 3>;
namespace fs = std::filesystem;

static void require(bool ok, const char *msg) {
  if (!ok)
    throw InputError(msg);
}
static D3 sub(const Vec3 &a, const Vec3 &b) {
  return {double(a[0]) - b[0], double(a[1]) - b[1], double(a[2]) - b[2]};
}
static double dot(const D3 &a, const D3 &b) {
  return std::inner_product(a.begin(), a.end(), b.begin(), 0.);
}
static D3 cross(const D3 &a, const D3 &b) {
  return {a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2],
          a[0] * b[1] - a[1] * b[0]};
}
static D3 world(const Vec3 &p, const Matrix &m) {
  D3 q{};
  for (unsigned i = 0; i < 3; ++i)
    q[i] = m[12 + i] + double(m[i]) * p[0] + double(m[4 + i]) * p[1] +
           double(m[8 + i]) * p[2];
  return q;
}

struct Part {
  size_t prim{};
  std::vector<Index> faces;
  Primitive input;
  Bounds world_box;
  Json info;
  bool neighbors{}, internal{}, endpoint{}, update{};
  std::vector<size_t> nearby;
  std::set<std::array<Index, 3>> fixed_faces;
  std::set<Index> fixed_vertices;
  std::optional<Primitive> replacement;
};

static Primitive extract(const Primitive &p, const std::vector<Index> &faces) {
  Primitive out;
  out.material = p.material;
  for (const auto &a : p.attributes)
    out.attributes.push_back({a.semantic, a.width, {}, a.uv_error_scale});
  std::map<Index, Index> vertices, wedges;
  for (auto f : faces)
    for (size_t j = 0; j < 3; ++j) {
      auto c = p.corners.at(3 * f + j);
      auto [v, nv] = vertices.emplace(c.vertex, Index(vertices.size()));
      auto [w, nw] = wedges.emplace(c.wedge, Index(wedges.size()));
      if (nv)
        out.positions.push_back(p.positions.at(c.vertex));
      if (nw)
        for (size_t k = 0; k < p.attributes.size(); ++k)
          out.attributes[k].values.push_back(
              p.attributes[k].values.at(c.wedge));
      out.corners.push_back({v->second, w->second});
    }
  out.wedge_count = wedges.size();
  return out;
}

static double box_gap(const Bounds &a, const Bounds &b) {
  D3 gap{};
  for (unsigned i = 0; i < 3; ++i)
    gap[i] = std::max({0., a.min[i] - b.max[i], b.min[i] - a.max[i]});
  return std::sqrt(dot(gap, gap));
}

// A planar chart with one affine UV field and constant shading frame retains
// the material interpolation when only triangulation changes. Seams veto this
// proof.
static bool flat_sheet(const Primitive &p) {
  D3 best{};
  double area = 0;
  Vec3 origin{};
  for (size_t i = 0; i < p.corners.size(); i += 3) {
    auto a = p.positions[p.corners[i].vertex];
    auto n = cross(sub(p.positions[p.corners[i + 1].vertex], a),
                   sub(p.positions[p.corners[i + 2].vertex], a));
    if (dot(n, n) > area) {
      best = n;
      area = dot(n, n);
      origin = a;
    }
  }
  double limit = std::sqrt(area) * measure(p).bounds.diagonal() * 1e-6;
  return area > 0 && std::ranges::all_of(p.positions, [&](auto v) {
           return std::abs(dot(best, sub(v, origin))) <= limit;
         });
}

static bool affine_plane(const Primitive &p, bool frame) {
  auto at = [&](size_t j) -> const Vec3 & {
    return p.positions[p.corners[j].vertex];
  };
  D3 u = sub(at(1), at(0)), v = sub(at(2), at(0)), n = cross(u, v);
  double det = dot(n, n), diag = measure(p).bounds.diagonal();
  if (det <= 0 || diag <= 0)
    return false;
  for (size_t i = 0; i < p.corners.size(); ++i) {
    D3 w = sub(at(i), at(0));
    if (std::abs(dot(n, w)) > std::sqrt(det) * diag * 1e-7)
      return false;
    if (!frame)
      continue;
    double s = dot(cross(w, v), n) / det, t = dot(cross(u, w), n) / det;
    for (const auto &a : p.attributes) {
      const auto &val = a.values[p.corners[i].wedge];
      const auto &origin = a.values[p.corners[0].wedge];
      for (size_t j = 0; j < a.width; ++j) {
        double expect = origin[j];
        if (a.semantic == "TEXCOORD_0")
          expect += s * (double(a.values[p.corners[1].wedge][j]) - origin[j]) +
                    t * (double(a.values[p.corners[2].wedge][j]) - origin[j]);
        else if (a.semantic != "NORMAL" && a.semantic != "TANGENT")
          return false;
        if (std::abs(val[j] - expect) > 1e-7)
          return false;
      }
    }
  }
  return true;
}

// Only admit closed convex components with an inscribed ball of known radius.
// Indentations, including thin folds on otherwise thick objects, fail the
// support-plane test.
static bool thick_convex(const Primitive &p, const Bounds &b) {
  if (p.corners.size() / 3 * p.positions.size() > 20000000)
    return false;
  D3 center{};
  for (auto v : p.positions)
    for (int k = 0; k < 3; ++k)
      center[k] += double(v[k]) / p.positions.size();
  const double diag = b.diagonal();
  if (diag <= 0)
    return false;
  for (size_t i = 0; i < p.corners.size(); i += 3) {
    const auto &a = p.positions[p.corners[i].vertex];
    D3 n = cross(sub(p.positions[p.corners[i + 1].vertex], a),
                 sub(p.positions[p.corners[i + 2].vertex], a));
    auto length = std::sqrt(dot(n, n));
    if (length <= 0)
      return false;
    for (auto &x : n)
      x /= length;
    D3 c{center[0] - a[0], center[1] - a[1], center[2] - a[2]};
    double side = dot(n, c);
    if (std::abs(side) < 0.08 * diag)
      return false;
    for (auto &v : p.positions)
      if (dot(n, sub(v, a)) * (side > 0 ? 1 : -1) < -1e-7 * diag)
        return false;
  }
  return true;
}

static Json quality(const Primitive &a, const Primitive &b) {
  auto q = compare(a, b, {.0005, .002});
  auto x = analyze(a), y = analyze(b);
  if (y.edge_components != x.edge_components ||
      y.bow_ties.size() > x.bow_ties.size() ||
      y.coincident_faces > x.coincident_faces)
    q.violations.push_back("topology_changed");
  return {{"p95", q.p95},
          {"max", q.maximum},
          {"normal_p95",
           q.has_normals ? Json(q.normal_p95_degrees) : Json(nullptr)},
          {"uv_p95", q.has_uv ? Json(q.uv_p95) : Json(nullptr)},
          {"bounds_delta", q.bounds_delta},
          {"violations", q.violations}};
}

static Json summary(IntersectionAnalysis const &scan) {
  auto result = scan.report;
  result.erase("details");
  result.erase("representatives");
  result["retained_findings"] = scan.findings.size();
  result["finding_value_size_bytes"] =
      sizeof(decltype(scan.findings)::value_type);
  result["finding_bounds_payload_bytes"] =
      scan.findings.size() * sizeof(Bounds);
  return result;
}

struct Groups {
  std::vector<Part> parts;
  std::vector<std::vector<size_t>> owner;
};

static Groups split(const GlbAsset &asset) {
  const auto &scene = asset.scene;
  require(scene.meshes.size() == 1 && scene.instances.size() == 1,
          "single mesh and instance required");
  const auto &mesh = scene.meshes[0];
  const auto &instance = scene.instances[0];
  require(invertible_instance(instance.world), "noninvertible instance");
  Groups groups;
  for (size_t pi = 0; pi < mesh.primitives.size(); ++pi) {
    const auto &p = mesh.primitives[pi];
    auto topo = analyze(p);
    groups.owner.emplace_back(topo.face_component.size());
    std::map<Index, size_t> by_root;
    for (Index i = 0; i < topo.face_component.size(); ++i) {
      auto [it, fresh] =
          by_root.emplace(topo.face_component[i], groups.parts.size());
      if (fresh) {
        groups.parts.emplace_back();
        groups.parts.back().prim = pi;
      }
      groups.parts[it->second].faces.push_back(i);
      groups.owner.back()[i] = it->second;
    }
  }
  require(groups.parts.size() <= 4096, "component_limit");
  for (auto &part : groups.parts) {
    part.input = extract(mesh.primitives[part.prim], part.faces);
    for (auto v : part.input.positions)
      part.world_box.add(world(v, instance.world));
    Json runs = Json::array();
    for (size_t start = 0; start < part.faces.size();) {
      size_t end = start + 1;
      while (end < part.faces.size() &&
             part.faces[end] == part.faces[end - 1] + 1)
        ++end;
      runs.push_back({part.faces[start], end - start});
      start = end;
    }
    part.info = {{"source_face_runs", runs},
                 {"id", "n" + std::to_string(instance.node) + "/p" +
                            std::to_string(part.prim) + "/f" +
                            std::to_string(part.faces.front())},
                 {"primitive", part.prim},
                 {"first_face", part.faces.front()},
                 {"triangles", part.faces.size()},
                 {"world_min", part.world_box.min},
                 {"world_max", part.world_box.max}};
  }
  return groups;
}

static Json graph(Groups &groups, const IntersectionAnalysis &scan,
                  double margin) {
  auto &parts = groups.parts;
  std::map<std::pair<size_t, size_t>, Json> edges;
  std::vector<size_t> order(parts.size());
  std::iota(order.begin(), order.end(), 0);
  std::ranges::sort(order, [&](size_t a, size_t b) {
    return parts[a].world_box.min[0] < parts[b].world_box.min[0];
  });
  size_t comparisons = 0;
  for (size_t i = 0; i < order.size(); ++i)
    for (size_t j = i + 1; j < order.size(); ++j) {
      auto a = order[i], b = order[j];
      if (parts[b].world_box.min[0] > parts[a].world_box.max[0] + margin)
        break;
      require(++comparisons <= 1000000, "component broad phase limit");
      double gap = box_gap(parts[a].world_box, parts[b].world_box);
      if (gap <= margin) {
        require(edges.size() < 65536, "component edge limit");
        edges[std::minmax(a, b)] = {{"box_gap_lower_bound", gap},
                                    {"types", Json::object()}};
        parts[a].neighbors = parts[b].neighbors = true;
      }
    }
  for (const auto &[pair, kind] : scan.findings) {
    auto a = groups.owner.at(pair[0][2]).at(pair[0][3]),
         b = groups.owner.at(pair[1][2]).at(pair[1][3]);
    auto key = std::minmax(a, b);
    auto &edge = edges[key];
    if (!edge.contains("types"))
      edge["types"] = Json::object();
    auto &types = edge["types"];
    types[kind] = types.value(kind, 0u) + 1;
    if (!edge.contains("witness_faces"))
      edge["witness_faces"] = pair;
    if (a == b)
      parts[a].internal = true;
    else
      parts[a].neighbors = parts[b].neighbors = true;
  }
  Json rows = Json::array();
  for (auto &[ab, row] : edges) {
    if (ab.first != ab.second) {
      parts[ab.first].nearby.push_back(ab.second);
      parts[ab.second].nearby.push_back(ab.first);
    }
    row["a"] = parts[ab.first].info["id"];
    row["b"] = parts[ab.second].info["id"];
    rows.push_back(row);
  }
  return {{"edges", rows},
          {"sweep_pairs", comparisons},
          {"margin_world", margin},
          {"narrow_complete", scan.complete}};
}

// Exact oriented wedges on all faces within the neighbor envelope form the
// immutable zone.
static std::set<std::array<Index, 3>>
zone(const Primitive &p, const Part &part, const Groups &g,
     const Matrix &transform, double margin, std::set<Index> *locks = nullptr) {
  std::set<std::array<Index, 3>> faces;
  for (size_t i = 0; i < p.corners.size(); i += 3) {
    Bounds b;
    std::array<Index, 3> w{};
    for (int k = 0; k < 3; ++k) {
      auto c = p.corners[i + k];
      b.add(world(p.positions[c.vertex], transform));
      w[k] = c.wedge;
    }
    if (!std::ranges::any_of(part.nearby, [&](size_t j) {
          return box_gap(b, g.parts[j].world_box) <= margin;
        }))
      continue;
    std::rotate(w.begin(), std::min_element(w.begin(), w.end()), w.end());
    faces.insert(w);
    if (locks)
      for (int k = 0; k < 3; ++k)
        locks->insert(p.corners[i + k].vertex);
  }
  return faces;
}

static void classify(Part &c, const GlbAsset &asset, bool complete) {
  const auto &p = c.input;
  auto a = analyze(p);
  auto &r = c.info;
  Json mat = p.material < 0 ? Json::object()
                            : asset.document.at("materials").at(p.material);
  bool mapped = mat.contains("normalTexture");
  bool defect =
      a.geometry.nonmanifold_edges || a.geometry.inconsistent_winding_edges ||
      a.geometry.degenerate_triangles || a.geometry.degenerate_uv_triangles ||
      a.coincident_faces || !a.bow_ties.empty();
  bool open = a.geometry.boundary_edges != 0;
  bool planar = !defect && open && flat_sheet(p);
  bool material_ok =
      !mapped || (planar && !a.seam_edges && p.attribute("TEXCOORD_0") &&
                  p.attribute("NORMAL") && affine_plane(p, true) &&
                  mat.at("normalTexture").value("texCoord", 0) == 0 &&
                  !mat.at("normalTexture").contains("extensions"));
  bool convex = !defect && !open && thick_convex(p, a.geometry.bounds);
  bool zone_ok = !c.neighbors || (c.faces.size() * c.nearby.size() <= 1000000 &&
                                  open && planar && !c.nearby.empty() &&
                                  c.fixed_faces.size() < c.faces.size());
  bool clean = complete && !defect && !c.internal && zone_ok;
  c.endpoint =
      clean && material_ok && (planar || convex) && c.faces.size() >= 4;
  bool streams = true;
  Json attrs = Json::array();
  for (auto &s : p.attributes) {
    attrs.push_back(s.semantic);
    streams &= s.semantic == "NORMAL" || s.semantic == "TEXCOORD_0";
  }
  bool supported = std::ranges::all_of(p.attributes, [](const auto &a) {
    return a.semantic == "NORMAL" || a.semantic == "TEXCOORD_0" ||
           a.semantic == "TANGENT";
  });
  c.endpoint &= supported;
  c.update = c.endpoint && convex && !mapped && streams;
  r.update(
      Json{{"geometry_vertices", p.positions.size()},
           {"render_vertices", p.wedge_count},
           {"boundary_edges", a.geometry.boundary_edges},
           {"winding_errors", a.geometry.inconsistent_winding_edges},
           {"nonmanifold_edges", a.geometry.nonmanifold_edges},
           {"bow_ties", a.bow_ties.size()},
           {"degenerates", a.geometry.degenerate_triangles},
           {"degenerate_uv", a.geometry.degenerate_uv_triangles},
           {"coincident_faces", a.coincident_faces},
           {"seam_edges", a.seam_edges},
           {"material", p.material},
           {"normal_map", mapped},
           {"attributes", attrs},
           {"internal_finding_observed", c.internal},
           {"neighbor_or_contact", c.neighbors},
           {"protected_faces", c.fixed_faces.size()},
           {"protected_vertices", c.fixed_vertices.size()},
           {"planar", planar},
           {"convex_thickness_certificate", convex},
           {"affine_frame_proven", mapped && material_ok},
           {"strategies", {{"endpoint", c.endpoint}, {"update", c.update}}},
           {"class", !complete                   ? "UNKNOWN"
                     : !supported                ? "UNSUPPORTED"
                     : defect                    ? "DEFECTIVE"
                     : c.internal || c.neighbors ? "CONTACT_SENSITIVE"
                     : !material_ok              ? "MATERIAL_SENSITIVE"
                     : !planar && !convex        ? "FEATURE_SENSITIVE"
                     : open                      ? "CLEAN_OPEN"
                                                 : "CLEAN_CLOSED"}});
}

// Extend the existing streams only for replaced faces. Authored corners of
// protected faces retain their original indices, including splits shared across
// otherwise separate fans.
static void assemble(Primitive &dst, const Primitive &src, const Groups &g,
                     size_t pi) {
  dst.corners.clear();
  for (Index f = 0; f < src.corners.size() / 3; ++f) {
    const auto &c = g.parts[g.owner[pi][f]];
    if (!c.replacement) {
      dst.corners.insert(dst.corners.end(), src.corners.begin() + 3 * f,
                         src.corners.begin() + 3 * f + 3);
      continue;
    }
    if (f != c.faces.front())
      continue;
    const auto &p = *c.replacement;
    auto v = Index(dst.positions.size()), w = Index(dst.wedge_count);
    dst.positions.insert(dst.positions.end(), p.positions.begin(),
                         p.positions.end());
    for (size_t i = 0; i < p.attributes.size(); ++i)
      dst.attributes[i].values.insert(dst.attributes[i].values.end(),
                                      p.attributes[i].values.begin(),
                                      p.attributes[i].values.end());
    dst.wedge_count += p.wedge_count;
    for (auto corner : p.corners)
      dst.corners.push_back({v + corner.vertex, w + corner.wedge});
  }
}
static Json verify(const GlbAsset &input, const GlbAsset &candidate,
                   const IntersectionAnalysis &base) {
  auto &source = input.scene;
  auto &out = candidate.scene;
  require(source.meshes.size() == out.meshes.size(), "mesh layout mismatch");
  auto origins = intersection_origins(source, out, false);
  auto contact = intersections(out, &source, &base, &origins);
  Json q = Json::array();
  bool ok = equivalent_payload(input, candidate) && contact.passed;
  for (size_t i = 0; i < source.meshes.size(); ++i) {
    auto &a = source.meshes[i].primitives;
    auto &b = out.meshes[i].primitives;
    require(a.size() == b.size(), "primitive layout mismatch");
    for (size_t j = 0; j < a.size(); ++j) {
      auto r = quality(a[j], b[j]);
      ok &= r.at("violations").empty();
      q.push_back(r);
    }
  }
  auto bounds = measure(source).world_bounds;
  auto actual = measure(out).world_bounds;
  double bound_delta = std::max(box_gap(bounds, actual), 0.);
  for (size_t i = 0; i < 3; ++i)
    bound_delta =
        std::max({bound_delta, std::abs(bounds.min[i] - actual.min[i]),
                  std::abs(bounds.max[i] - actual.max[i])});
  bound_delta /= std::max(bounds.diagonal(), 1e-30);
  return {{"geometry", q},
          {"intersection", summary(contact)},
          {"same_payload", equivalent_payload(input, candidate)},
          {"same_pivots", true},
          {"world_bounds_delta", bound_delta},
          {"passed", ok && bound_delta <= .002}};
}

// Private staging and a same-volume hard link give the standalone generator
// no-replace semantics even if two jobs race for the same final pathname.
class DiagnosticOutput {
public:
  explicit DiagnosticOutput(fs::path out)
      : target(std::move(out)), folder(target) {
    folder += ".component-staging";
    require(fs::create_directory(folder), "staging destination busy");
  }
  DiagnosticOutput(const DiagnosticOutput &) = delete;
  DiagnosticOutput &operator=(const DiagnosticOutput &) = delete;
  ~DiagnosticOutput() {
    std::error_code ignored;
    fs::remove(file(), ignored);
    fs::remove(folder, ignored);
  }
  fs::path file() const { return folder / "candidate.glb"; }
  void finish() const { fs::create_hard_link(file(), target); }

private:
  fs::path target, folder;
};

static Json study(const std::string &mode, const fs::path &input,
                  const fs::path &output) {
  require(mode == "inspect" || mode == "bounded" || mode == "endpoint" ||
              mode == "mixed" || mode == "verify" || mode == "passthrough",
          "invalid study mode");
  auto asset = read_glb_scalar_specular(input);
  auto &source = asset.scene;
  require(measure(source).geometry.triangles <= 65536, "study face limit");
  auto groups = split(asset);
  IntersectionLimits limits;
  if (mode == "bounded")
    limits.findings = 512;
  auto base = intersections(source, nullptr, nullptr, nullptr, {}, limits);
  if (mode == "verify")
    return verify(asset, read_glb_scalar_specular(output), base);
  Json result = {
      {"mode", mode},
      {"scan", summary(base)},
      {"parts", Json::array()},
      {"graph",
       graph(groups, base, .015 * measure(source).world_bounds.diagonal())}};
  double margin = result["graph"]["margin_world"];
  size_t changed = 0;
  for (auto &part : groups.parts) {
    if (base.complete && !part.nearby.empty() &&
        part.faces.size() * part.nearby.size() <= 1000000)
      part.fixed_faces =
          zone(part.input, part, groups, source.instances.front().world, margin,
               &part.fixed_vertices);
    classify(part, asset, base.complete);
    auto &r = part.info;
    r["after_triangles"] = part.faces.size();
    r["action"] = "preserve";
    if ((mode == "endpoint" || mode == "mixed") && part.endpoint) {
      bool update = mode == "mixed" && part.update;
      try {
        auto &p = part.input;
        Primitive proposed;
        if (update)
          proposed = place_component(p, "update", .5, r["placement"]);
        else {
          auto topo = analyze(p);
          std::vector<Index> locks;
          for (Index i = 0; i < topo.protected_vertices.size(); ++i)
            if (topo.protected_vertices[i])
              locks.push_back(i);
          locks.insert(locks.end(), part.fixed_vertices.begin(),
                       part.fixed_vertices.end());
          SimplificationTuning tuning{};
          tuning.additional_locks = locks;
          tuning.preserve_folds = true;
          proposed =
              cpu_backend()
                  .simplify(p, std::max<size_t>(1, part.faces.size() / 2),
                            .002f, tuning)
                  .primitive;
        }
        if (!part.nearby.empty())
          require(zone(proposed, part, groups, source.instances.front().world,
                       margin) == part.fixed_faces,
                  "neighbor_zone_changed");
        for (auto corner : proposed.corners) {
          auto point = world(proposed.positions[corner.vertex],
                             source.instances.front().world);
          for (int k = 0; k < 3; ++k)
            require(point[k] >= part.world_box.min[k] &&
                        point[k] <= part.world_box.max[k],
                    "world_component_bounds_expansion");
        }
        auto local = quality(p, proposed);
        r["local"] = local;
        require(local.at("violations").empty(), "local_quality");
        require(proposed.corners.size() < p.corners.size(), "no_reduction");
        if (r.at("affine_frame_proven") == true)
          require(affine_plane(proposed, true), "changed_tangent_field");
        r["action"] = update ? "vertex_update" : "endpoint";
        r["after_triangles"] = proposed.corners.size() / 3;
        part.replacement = std::move(proposed);
        ++changed;
      } catch (const InputError &e) {
        r["veto"] = e.what();
      }
    }
    result["parts"].push_back(r);
  }
  result["changed_count"] = changed;
  if (mode == "inspect" || mode == "bounded" ||
      (!changed && mode != "passthrough")) {
    result["status"] =
        mode == "inspect" || mode == "bounded" ? "inventory" : "no_change";
    return result;
  }
  require(fs::symlink_status(output).type() == fs::file_type::not_found,
          "new destination required");
  DiagnosticOutput destination(output);
  auto scene = source;
  if (mode == "passthrough") {
    require(fs::copy_file(input, destination.file()), "copy failed");
  } else {
    auto &parts = scene.meshes.at(0).primitives;
    for (size_t i = 0; i < parts.size(); ++i)
      assemble(parts[i], source.meshes[0].primitives[i], groups, i);
    auto origins = intersection_origins(source, scene, false);
    auto native = intersections(scene, &source, &base, &origins);
    result["assembled_intersection"] = summary(native);
    if (!native.passed) {
      result["status"] = "native_intersection_veto";
      return result;
    }
    write_glb(asset, scene, destination.file(),
              PositionEncoding::preserve_exact_u16);
  }
  auto decoded = read_glb_scalar_specular(destination.file());
  result["exact_assembled_readback"] =
      equivalent_geometry(scene, decoded.scene);
  result["global"] = verify(asset, decoded, base);
  result["status"] = result["exact_assembled_readback"] == true &&
                             result["global"]["passed"] == true
                         ? "needs_visual"
                         : "veto";
  destination.finish();
  return result;
}

#ifdef _WIN32
int wmain(int argc, wchar_t **argv) {
#else
int main(int argc, char **argv) {
#endif
  try {
    if (argc < 3 || argc > 4)
      throw InputError("MODE INPUT [OUTPUT]");
    std::string mode = fs::path(argv[1]).string();
    require((mode == "bounded" || mode == "inspect") ? argc == 3 : argc == 4,
            "invalid output arguments");
    auto result =
        study(mode, argv[2], argc == 4 ? fs::path(argv[3]) : fs::path{});
    std::cout << result.dump() << '\n';
    return 0;
  } catch (const std::exception &e) {
    std::cerr << e.what() << '\n';
    return 4;
  }
}
