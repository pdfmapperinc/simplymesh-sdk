// Offline diagnostic candidate generator. The visual host handles final
// admission.
#include "assetopt/backend.hpp"
#include "assetopt/glb.hpp"
#include "assetopt/intersections.hpp"
#include "assetopt/quality.hpp"
#include "assetopt/topology.hpp"
#include <algorithm>
#include <chrono>
#include <cmath>
#include <fstream>
#include <iostream>
#include <meshoptimizer.h>
#include <numeric>
#include <set>

using namespace assetopt;
using Json = nlohmann::json;
using Clock = std::chrono::steady_clock;
using D3 = std::array<double, 3>;
static double ms(Clock::time_point t) {
  return std::chrono::duration<double, std::milli>(Clock::now() - t).count();
}
static void require(bool b, const char *why) {
  if (!b)
    throw InputError(why);
}
static D3 diff(const Vec3 &a, const Vec3 &b) {
  return {double(a[0]) - b[0], double(a[1]) - b[1], double(a[2]) - b[2]};
}
static D3 cross(D3 a, D3 b) {
  return {a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2],
          a[0] * b[1] - a[1] * b[0]};
}
static double dot(D3 a, D3 b) {
  return std::inner_product(a.begin(), a.end(), b.begin(), 0.0);
}
static D3 normal(const Primitive &p, size_t f) {
  const auto pos = [&](int j) -> const auto & {
    return p.positions.at(p.corners.at(3 * f + j).vertex);
  };
  return cross(diff(pos(1), pos(0)), diff(pos(2), pos(0)));
}
static double volume(const Primitive &p) {
  double x = 0;
  const auto origin = p.positions.at(p.corners.front().vertex);
  for (size_t i = 0; i < p.corners.size() / 3; ++i)
    x += dot(diff(p.positions[p.corners[3 * i].vertex], origin), normal(p, i)) /
         6;
  return x;
}
static void clean(const MeshAnalysis &a) {
  require(!a.geometry.boundary_edges, "open_boundary");
  require(a.edge_components == 1 && a.geometry.components == 1,
          "multiple_components");
  require(!a.geometry.nonmanifold_edges &&
              !a.geometry.inconsistent_winding_edges &&
              !a.geometry.degenerate_triangles &&
              !a.geometry.degenerate_uv_triangles && a.bow_ties.empty() &&
              !a.coincident_faces,
          "defective_topology");
}
static void contacts(const SceneAsset &s) {
  auto r = intersections(s);
  require(r.complete && r.report.at("confirmed") == 0 &&
              r.report.at("semantic_unknown") == 0 &&
              r.report.at("numerically_ambiguous") == false,
          "source_or_result_contacts");
}
static void generate(const std::string &method, const char *source,
                     const char *destination, double ratio, Json &r) {
  require(method == "update" || method == "endpoints" || method == "attr",
          "unknown_method");
  require(std::isfinite(ratio) && ratio > 0 && ratio < 1, "invalid_ratio");
  auto t = Clock::now();
  const auto asset = read_glb(source);
  r["decode_ms"] = ms(t);
  require(asset.scene.meshes.size() == 1 && asset.scene.instances.size() == 1 &&
              asset.scene.meshes[0].primitives.size() == 1,
          "multiple_meshes_primitives_or_instances");
  auto &p = asset.scene.meshes[0].primitives[0];
  require(p.corners.size() / 3 <= 65536, "face_resource_limit");
  auto topo = analyze(p);
  clean(topo);
  for (auto &m : asset.document.value("materials", Json::array()))
    require(!m.contains("normalTexture"), "tangent_frame_unverified");
  for (auto &a : p.attributes)
    require((a.semantic == "NORMAL" && a.width == 3) ||
                (a.semantic == "TEXCOORD_0" && a.width == 2),
            "unsupported_corner_attribute");
  t = Clock::now();
  contacts(asset.scene);
  r["input_intersection_ms"] = ms(t);
  const auto &b = topo.geometry.bounds;
  double diag = b.diagonal();
  for (size_t a = 0; a < 3; a++)
    require((b.max[a] - b.min[a]) / diag > .015, "thin_extent");
  std::vector<bool> fixed = topo.protected_vertices;
  for (auto &[edge, incident] : topo.edges) {
    if (incident.size() != 2)
      continue;
    auto u = normal(p, incident[0].face), v = normal(p, incident[1].face);
    if (dot(u, v) <
        std::cos(35 * std::acos(-1.) / 180) * std::sqrt(dot(u, u) * dot(v, v)))
      fixed[edge.first] = fixed[edge.second] = true;
  }
  std::vector<Index> extra;
  for (size_t i = 0; i < fixed.size(); ++i)
    if (fixed[i])
      extra.push_back(Index(i));
  const size_t target = std::clamp<size_t>(
      std::llround(p.corners.size() / 3 * ratio), 1, p.corners.size() / 3 - 1);
  SimplifierTrace trace;
  SimplificationTuning tuning{};
  tuning.trace = &trace;
  tuning.additional_locks = extra;
  t = Clock::now();
  auto endpoint = cpu_backend().simplify(p, target, .002f, tuning);
  r["attribute_generator_ms"] = ms(t);
  require(!trace.input_indices.empty(), "no_trace");
  std::vector<Index> wedge_vertex(p.wedge_count, no_origin);
  for (auto c : p.corners)
    wedge_vertex[c.wedge] = c.vertex;
  std::vector<float> weights, attrs;
  for (auto &a : p.attributes)
    for (unsigned j = 0; j < a.width; ++j)
      weights.push_back(a.semantic == "NORMAL" ? .25f : .20f);
  for (size_t w = 0; w < p.wedge_count; ++w)
    for (auto &a : p.attributes)
      attrs.insert(attrs.end(), a.values[w].begin(),
                   a.values[w].begin() + a.width);
  auto pos = trace.normalized_positions;
  auto indices = trace.input_indices;
  float error = endpoint.estimated_error;
  r["requested_triangles"] = target;
  r["locked_wedges"] =
      std::count_if(trace.explicit_locks.begin(), trace.explicit_locks.end(),
                    [](auto x) { return x != 0; });
  r["weights"] = weights;
  r["target_error_diagonal"] = .002;
  r["method"] = method;
  t = Clock::now();
  if (method == "attr")
    indices = trace.output_indices;
  else {
    size_t n = meshopt_simplifyWithUpdate(
        indices.data(), indices.size(), pos.front().data(), pos.size(),
        sizeof(Vec3), attrs.empty() ? nullptr : attrs.data(),
        weights.size() * sizeof(float),
        weights.empty() ? nullptr : weights.data(), weights.size(),
        trace.explicit_locks.data(), target * 3, .002f,
        meshopt_SimplifyLockBorder | meshopt_SimplifyErrorAbsolute, &error);
    indices.resize(n);
  }
  r["update_api_ms"] = ms(t);
  r["internal_error"] = error;
  require(indices.size() >= 3 && indices.size() % 3 == 0, "empty_indices");
  auto scene = asset.scene;
  auto &dst = scene.meshes[0].primitives[0];
  dst.corners.clear();
  for (auto w : indices)
    dst.corners.push_back({wedge_vertex.at(w), w});
  auto before_move = dst;
  std::vector<bool> used(p.wedge_count), assigned(p.positions.size());
  for (auto w : indices)
    used[w] = true;
  double maxmove = 0;
  size_t moved = 0;
  t = Clock::now();
  if (method == "update")
    for (size_t w = 0; w < p.wedge_count; ++w)
      if (used[w]) {
        auto vi = wedge_vertex[w];
        auto q = p.positions[vi];
        if (pos[w] != trace.normalized_positions[w]) {
          require(!trace.explicit_locks[w], "moved_locked_wedge");
          for (size_t j = 0; j < 3; ++j)
            q[j] = float(double(pos[w][j]) * diag + (b.min[j] + b.max[j]) / 2);
        }
        if (assigned[vi])
          require(q == dst.positions[vi], "wedge_position_crack");
        assigned[vi] = true;
        dst.positions[vi] = q;
        auto delta = diff(q, p.positions[vi]);
        double d = std::sqrt(dot(delta, delta)) / diag;
        require(std::isfinite(d), "invalid_position");
        maxmove = std::max(maxmove, d);
        moved += d > 0;
        size_t offset = w * weights.size();
        for (auto &a : dst.attributes) {
          auto v = a.values[w];
          for (unsigned j = 0; j < a.width; ++j)
            v[j] = attrs[offset++];
          if (trace.explicit_locks[w]) {
            require(v == a.values[w], "modified_locked_attributes");
            continue;
          }
          if (a.semantic == "NORMAL") {
            double n = std::sqrt(double(v[0]) * v[0] + double(v[1]) * v[1] +
                                 double(v[2]) * v[2]);
            require(n > 1e-12 && std::isfinite(n), "invalid_normal");
            for (size_t j = 0; j < 3; ++j)
              v[j] /= n;
          }
          for (unsigned j = 0; j < a.width; ++j)
            require(std::isfinite(v[j]), "invalid_attribute");
          a.values[w] = v;
        }
      }
  r["apply_positions_attributes_ms"] = ms(t);
  r["moved_wedges"] = moved;
  r["max_displacement_over_diag"] = maxmove;
  r["triangles"] = indices.size() / 3;
  for (size_t j = 0; j < indices.size() / 3; ++j)
    require(dot(normal(before_move, j), normal(dst, j)) > 0,
            "triangle_flip_or_zero");
  double v0 = volume(p), v1 = volume(dst);
  require(v0 * v1 > 0, "signed_volume_flip");
  r["volume_relative_change"] = std::abs(v1 / v0 - 1);
  require(std::abs(v1 / v0 - 1) < .02, "volume_change");
  clean(analyze(dst));
  t = Clock::now();
  write_glb(asset, scene, destination, PositionEncoding::preserve_exact_u16);
  r["export_ms"] = ms(t);
  t = Clock::now();
  auto decoded = read_glb(destination);
  require(equivalent_payload(asset, decoded), "payload_changed");
  clean(analyze(decoded.scene.meshes[0].primitives[0]));
  r["decoded_ms"] = ms(t);
  t = Clock::now();
  contacts(decoded.scene);
  r["decoded_intersection_ms"] = ms(t);
  r["stage"] = "diagnostic_only";
  r["exact_face_lineage"] = false;
}
int main(int argc, char **argv) {
  if (argc != 6)
    return 2;
  namespace fs = std::filesystem;
  try {
    const fs::path dst = argv[3], log = argv[5];
    if (fs::weakly_canonical(dst) == fs::weakly_canonical(log) ||
        fs::symlink_status(dst).type() != fs::file_type::not_found ||
        fs::symlink_status(log).type() != fs::file_type::not_found) {
      std::cerr << "Provide two distinct new output paths.\n";
      return 2;
    }
  } catch (const fs::filesystem_error &e) {
    std::cerr << e.what() << '\n';
    return 2;
  }
  Json report;
  int code = 0;
  try {
    generate(argv[1], argv[2], argv[3], std::stod(argv[4]), report);
  } catch (const std::exception &e) {
    report["reason"] = e.what();
    code = 4;
  }
  std::ofstream f(argv[5]);
  f << report.dump(2) << "\n";
  return f ? code : 2;
}
