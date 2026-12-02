// Research adapter for complete, strictly mapped SDK contact inventories.
#include "assetopt/glb.hpp"
#include "assetopt/intersections.hpp"
#include "assetopt/protection.hpp"
#include <fstream>
#include <iostream>
#include <set>

using namespace assetopt;
using Json = nlohmann::json;

static SceneAsset load_single(const char* path) {
    auto s = read_glb(path).scene;
    if (s.meshes.size() != 1 || s.meshes[0].primitives.size() != 1 || s.instances.size() != 1)
        throw InputError("requires one instance of one primitive");
    return s;
}

static Json inventory(const IntersectionAnalysis& analysis) {
    if (!analysis.complete) throw InputError("incomplete intersection inventory");
    Json rows = Json::array();
    for (const auto& [pair, label] : analysis.findings)
        rows.push_back({pair[0][3], pair[1][3], label});
    return {{"metrics", analysis.report}, {"pairs", rows}};
}

int main(int argc, char** argv) {
    try {
        if (argc != 2 && argc != 6) throw InputError("mesh OR original repaired p03.json candidate origin.json");
        auto original = load_single(argv[1]);
        auto baseline = intersections(original);
        if (argc == 2) {
            std::cout << inventory(baseline).dump() << '\n';
            return 0;
        }
        auto repaired = load_single(argv[2]), candidate = load_single(argv[4]);
        const auto& a = repaired.meshes[0].primitives[0];
        const auto& b = candidate.meshes[0].primitives[0];
        if (!a.attributes.empty() || !b.attributes.empty() || a.material != b.material ||
            repaired.instances[0].world != candidate.instances[0].world ||
            repaired.instances[0].local != candidate.instances[0].local)
            throw InputError("unsupported attributes or changed placement");
        std::ifstream p03_file(argv[3]), origin_file(argv[5]);
        const auto p03 = Json::parse(p03_file).at("primitives").at(0).at("repaired_face_to_source_face");
        auto origins = Json::parse(origin_file).at("faces");
        if (p03.size() != a.corners.size()/3 || origins.size() != b.corners.size()/3)
            throw InputError("invalid lineage cardinality");
        std::vector<Index> to_original, to_repaired, composed;
        for (const auto& v : p03) to_original.push_back(v.is_null() ? no_origin : v.get<Index>());
        std::set<Index> seen;
        for (std::size_t f = 0; f < origins.size(); ++f) {
            Index id = origins[f].is_null() ? no_origin : origins[f].get<Index>();
            if (id != no_origin) {
                if (id >= to_original.size() || !seen.insert(id).second)
                    throw InputError("invalid claimed source face");
                for (unsigned c = 0; c < 3; ++c)
                    if (a.positions.at(a.corners.at(id*3+c).vertex) != b.positions.at(b.corners.at(f*3+c).vertex))
                        throw InputError("claimed source face changed");
            }
            to_repaired.push_back(id);
            composed.push_back(id == no_origin ? no_origin : to_original.at(id));
        }
        FaceOrigins repair_map{{to_original}}, candidate_map{{to_repaired}}, original_map{{composed}};
        auto ref = intersections(repaired, &original, &baseline, &repair_map);
        auto hit = intersections(candidate, &repaired, &ref, &candidate_map);
        auto orig_hit = intersections(candidate, &original, &baseline, &original_map);
        Json output = {{"baseline_ok", baseline.complete && ref.complete && ref.passed},
                       {"vs_repaired", inventory(hit)}, {"vs_original", inventory(orig_hit)}};
        output["protection"] = protect_defects(b, analyze(b), hit, 0, 0, to_repaired, false).report;
        std::cout << output.dump() << '\n';
    } catch (const std::exception& ex) {
        std::cerr << ex.what() << '\n';
        return 1;
    }
}
