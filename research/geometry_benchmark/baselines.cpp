// Research-only adapters. All methods keep the same glTF envelope and
// per-primitive material.
#include "assetopt/glb.hpp"
#include <algorithm>
#include <cmath>
#include <fstream>
#include <iostream>
#include <map>
#include <meshoptimizer.h>

using namespace assetopt;
using Json = nlohmann::json;

int main(int argc, char **argv) {
  try {
    if (argc < 4)
      throw InputError("raw INPUT OUTPUT RATIO | dump INPUT JSON | encode "
                       "INPUT OUTPUT JSON");
    const std::string mode = argv[1];
    const auto input = read_glb(argv[2]);
    auto scene = input.scene;
    if (mode == "dump") {
      Json rows = Json::array();
      for (const auto &m : scene.meshes)
        for (const auto &p : m.primitives) {
          Json row = {{"positions", p.positions},
                      {"vertices", Json::array()},
                      {"wedge", Json::array()},
                      {"attributes", Json::object()},
                      {"material", p.material}};
          for (const auto &c : p.corners) {
            row["vertices"].push_back(c.vertex);
            row["wedge"].push_back(c.wedge);
          }
          for (const auto &a : p.attributes)
            row["attributes"][a.semantic] = a.values;
          rows.push_back(std::move(row));
        }
      std::ofstream(argv[3]) << rows;
    } else if (mode == "raw" && argc == 5) {
      const double ratio = std::stod(argv[4]);
      if (!(ratio > 0 && ratio < 1))
        throw InputError("invalid budget");
      for (auto &m : scene.meshes)
        for (auto &p : m.primitives) {
          std::vector<Vec3> pos(p.wedge_count);
          std::vector<Corner> refs(p.wedge_count);
          std::vector<Index> indices;
          for (const auto &c : p.corners) {
            pos[c.wedge] = p.positions.at(c.vertex);
            refs[c.wedge] = c;
            indices.push_back(c.wedge);
          }
          std::vector<Index> output(indices.size());
          const auto target =
              std::max<size_t>(1, std::llround(indices.size() / 3 * ratio)) * 3;
          auto size = meshopt_simplify(
              output.data(), indices.data(), indices.size(), pos.front().data(),
              pos.size(), sizeof(Vec3), target, 1.f, 0, nullptr);
          if (size < 3 || size % 3)
            throw InputError("raw simplification returned empty mesh");
          p.corners.clear();
          for (size_t i = 0; i < size; ++i)
            p.corners.push_back(refs.at(output[i]));
        }
      write_glb(input, scene, argv[3], PositionEncoding::preserve_exact_u16);
    } else if (mode == "encode" && argc == 5) {
      std::ifstream stream(argv[4]);
      const auto rows = Json::parse(stream);
      size_t index = 0;
      for (auto &m : scene.meshes)
        for (auto &p : m.primitives) {
          const auto &row = rows.at(index++);
          p.positions = row.at("positions").get<std::vector<Vec3>>();
          p.corners.clear();
          std::map<std::pair<Index, std::vector<std::array<float, 4>>>, Index>
              unique;
          for (auto &a : p.attributes)
            a.values.clear();
          for (size_t i = 0; i < row.at("vertices").size(); ++i) {
            const auto v = row.at("vertices").at(i).get<Index>();
            if (v >= p.positions.size())
              throw InputError("invalid Blender vertex");
            std::vector<std::array<float, 4>> attrs;
            for (const auto &a : p.attributes)
              attrs.push_back(row.at("attributes")
                                  .at(a.semantic)
                                  .at(i)
                                  .get<std::array<float, 4>>());
            auto [it, fresh] =
                unique.try_emplace({v, attrs}, Index(unique.size()));
            if (fresh)
              for (size_t j = 0; j < attrs.size(); ++j)
                p.attributes[j].values.push_back(attrs[j]);
            p.corners.push_back({v, it->second});
          }
          p.wedge_count = unique.size();
        }
      if (index != rows.size())
        throw InputError("primitive count changed");
      write_glb(input, scene, argv[3], PositionEncoding::preserve_exact_u16);
    } else
      throw InputError("unsupported operation");
    return 0;
  } catch (const std::exception &e) {
    std::cerr << e.what() << '\n';
    return 2;
  }
}
