// Re-run the selected attribute_default call. Capture source corner
// representatives independently of its output GLB.
#include "assetopt/backend.hpp"
#include "assetopt/glb.hpp"
#include "assetopt/repair.hpp"
#include <fstream>
#include <iostream>
using namespace assetopt;
int main(int argc, char **argv) {
  try {
    if (argc != 5)
      throw InputError(
          "lineage SOURCE TARGET_FACE_BUDGET REPLAY_GLB CORNERS_U32LE");
    auto input = read_glb(argv[1]);
    if (input.scene.meshes.size() != 1 ||
        input.scene.meshes[0].primitives.size() != 1)
      throw InputError("single primitive required");
    auto &p = input.scene.meshes[0].primitives[0];
    auto repair = repair_conservatively(p, analyze(p));
    const auto &ref = repair.reference;
    auto stats = measure(ref);
    if (stats.nonmanifold_edges || stats.degenerate_triangles ||
        stats.inconsistent_winding_edges)
      throw InputError("benchmark requires unpartitioned source");
    std::vector<Index> representative(ref.wedge_count, generated_face);
    for (size_t i = 0; i < ref.corners.size(); ++i) {
      const auto c = repair.corner_sources.at(i);
      if (c == generated_face)
        throw InputError("synthetic corner");
      auto &old = representative.at(ref.corners[i].wedge);
      if (old != generated_face &&
          p.corners.at(old).wedge != p.corners.at(c).wedge)
        throw InputError("inconsistent corner lineage");
      old = c;
    }
    SimplifierTrace trace;
    SimplificationTuning tuning{};
    tuning.trace = &trace;
    auto result =
        cpu_backend().simplify(ref, std::stoul(argv[2]), .002f, tuning);
    if (trace.output_indices.size() != result.primitive.corners.size())
      throw InputError("trace length mismatch");
    std::ofstream log(argv[4], std::ios::binary);
    for (size_t i = 0; i < trace.output_indices.size(); ++i) {
      if (trace.output_indices[i] != result.primitive.corners[i].wedge)
        throw InputError("trace wedge mismatch");
      const auto v = representative.at(trace.output_indices[i]);
      if (v == generated_face)
        throw InputError("missing origin");
      for (int j = 0; j < 4; ++j)
        log.put(char((v >> (8 * j)) & 255));
    }
    log.close();
    if (!log)
      throw InputError("write failed");
    p = std::move(result.primitive);
    write_glb(input, input.scene, argv[3],
              PositionEncoding::preserve_exact_u16);
  } catch (const std::exception &e) {
    std::cerr << e.what() << '\n';
    return 2;
  }
}
