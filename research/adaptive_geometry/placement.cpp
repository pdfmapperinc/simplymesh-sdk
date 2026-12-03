#include "placement_kernel.hpp"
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

using namespace assetopt;
using Json = nlohmann::json;
using Clock = std::chrono::steady_clock;
static double ms(Clock::time_point t) {
  return std::chrono::duration<double, std::milli>(Clock::now() - t).count();
}
static void require(bool b, const char *why) {
  if (!b)
    throw InputError(why);
}
static void contacts(const SceneAsset &s) {
  auto r = intersections(s);
  require(r.complete && r.report.at("confirmed") == 0 &&
              r.report.at("semantic_unknown") == 0 &&
              r.report.at("numerically_ambiguous") == false,
          "source_or_result_contacts");
}
static void generate(const std::string &method,
                     const std::filesystem::path &source,
                     const std::filesystem::path &destination, double ratio,
                     Json &r) {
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
  check_placement_topology(analyze(p));
  for (auto &m : asset.document.value("materials", Json::array()))
    require(!m.contains("normalTexture"), "tangent_frame_unverified");
  t = Clock::now();
  for (const auto &a : p.attributes)
    require((a.semantic == "NORMAL" && a.width == 3) ||
                (a.semantic == "TEXCOORD_0" && a.width == 2),
            "unsupported_corner_attribute");
  contacts(asset.scene);
  r["input_intersection_ms"] = ms(t);
  auto scene = asset.scene;
  scene.meshes[0].primitives[0] = place_component(p, method, ratio, r);
  t = Clock::now();
  write_glb(asset, scene, destination, PositionEncoding::preserve_exact_u16);
  r["export_ms"] = ms(t);
  t = Clock::now();
  auto decoded = read_glb(destination);
  require(equivalent_payload(asset, decoded), "payload_changed");
  check_placement_topology(analyze(decoded.scene.meshes[0].primitives[0]));
  require(equivalent_geometry(scene, decoded.scene),
          "placement_readback_changed");
  r["decoded_ms"] = ms(t);
  t = Clock::now();
  contacts(decoded.scene);
  r["decoded_intersection_ms"] = ms(t);
  r["stage"] = "diagnostic_only";
  r["exact_face_lineage"] = false;
}
#ifdef _WIN32
int wmain(int argc, wchar_t **argv) {
#else
int main(int argc, char **argv) {
#endif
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
    generate(fs::path(argv[1]).string(), argv[2], argv[3],
             std::stod(fs::path(argv[4]).string()), report);
  } catch (const std::exception &e) {
    report["reason"] = e.what();
    code = 4;
  }
  std::ofstream f{fs::path(argv[5])};
  f << report.dump(2) << "\n";
  return f ? code : 2;
}
