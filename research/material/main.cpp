#include "material.hpp"
using namespace material;
int main(int argc, char **argv) {
    try {
        need(argc >= 2, "expected cast or probe");
        if (std::string(argv[1]) == "cast") {
            need(argc == 6, "cast SOURCE TARGET PLAN FRESH_DIRECTORY");
            std::ifstream in(argv[4]);
            J plan = J::parse(in);
            need(std::filesystem::create_directory(argv[5]), "fresh_directory_required");
            return bake(argv[2], argv[3], argv[5], plan) ? 0 : 4;
        } else if (std::string(argv[1]) == "probe") {
            need(argc == 4, "probe SOURCE REQUEST_JSON");
            auto asset = read_glb(argv[2]);
            Source index(asset.scene);
            auto sha = sha256_file(argv[2]);
            std::ifstream in(argv[3]);
            J tests = J::parse(in), rows = J::array();
            for (auto &req : tests) {
                int id = req.at("id");
                auto f = index.faces.at(id);
                if (req.contains("bary")) {
                    auto v = req.at("bary").get<std::array<double, 3>>();
                    V w(v.data());
                    rows.push_back({{"key", f.key(sha)},
                                    {"normal", vec(f.normal)},
                                    {"rgba_linear", vec(shade(asset, f, w, paint(asset, f.mat)))}});
                } else {
                    auto v = req.at("point").get<std::array<double, 3>>();
                    V point(v.data());
                    J hits = J::array();
                    for (auto h : index.query(point, f.normal, req.at("radius"), req.at("ray")))
                        hits.push_back({{"id", h.id}, {"w", vec(h.weights)}, {"d", h.distance}});
                    auto m = index.map(f, point, req.value("allow", true));
                    rows.push_back({{"key", f.key(sha)},
                                    {"normal", vec(f.normal)},
                                    {"hits", hits},
                                    {"status", m.status},
                                    {"reason", m.reason},
                                    {"selected", m.status == "PROJECTED" ? m.hit.id : -1}});
                }
            }
            std::cout << rows.dump() << "\n";
        } else
            throw InputError("unknown command");
        return 0;
    } catch (const std::exception &e) {
        std::cerr << e.what() << "\n";
        return 2;
    }
}
