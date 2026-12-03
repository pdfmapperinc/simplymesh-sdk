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
        } else if (std::string(argv[1]) == "trace") {
            need(argc == 5, "trace SOURCE TARGET SAMPLES_JSON");
            auto source = read_glb(argv[2]), target = read_glb(argv[3]);
            Source index(source.scene), surface(target.scene);
            bool exact = sha256_file(argv[2]) == sha256_file(argv[3]);
            std::ifstream in(argv[4]);
            J rows = J::array();
            for (const auto &req : J::parse(in)) {
                const int id = req.at("id");
                const auto &face = surface.faces.at(id);
                auto a = req.at("bary").get<std::array<double, 3>>();
                V w(a.data());
                weights_ok(w);
                V point = w[0] * face.p[0] + w[1] * face.p[1] + w[2] * face.p[2];
                auto m = exact ? Mapping{"EXACT", "ordered_source_corners", {id, w, 0, false}, 1}
                               : index.map(face, point, true);
                J row = {{"target", id},
                         {"target_bary", vec(w)},
                         {"world", vec(point)},
                         {"normal", vec(face.normal)},
                         {"status", m.status}};
                if (m.status == "EXACT" || m.status == "PROJECTED") {
                    const auto &f = index.faces.at(m.hit.id);
                    auto texture = paint(source, f.mat);
                    UV uv;
                    auto color = shade(source, f, m.hit.weights, texture, &uv);
                    UV image = image_uv(texture, uv);
                    row.update(
                        J{{"source", m.hit.id},
                          {"source_bary", vec(m.hit.weights)},
                          {"source_uv", vec(uv)},
                          {"image_uv", vec(image)},
                          {"image_pixel_edge_xy", {image.x() * texture.image.w, image.y() * texture.image.h}},
                          {"rgba", vec(color)}});
                }
                if (req.value("diagnostic", false)) {
                    row["reason"] = m.reason;
                    row["cage"] = .30 * face.h;
                    for (bool ray : {true, false}) {
                        auto &list = row[ray ? "rays" : "closest"] = J::array();
                        auto hits = index.query(point, face.normal, .30 * face.h, ray);
                        for (size_t h = 0; h < std::min<size_t>(hits.size(), 16); ++h) {
                            const auto &hit = hits[h];
                            const auto &f = index.faces[hit.id];
                            list.push_back({{"triangle", hit.id},
                                            {"distance", hit.distance},
                                            {"bary", vec(hit.weights)},
                                            {"normal", vec(f.normal)},
                                            {"dot", face.normal.dot(f.normal)},
                                            {"material", f.mat},
                                            {"component", f.component},
                                            {"wedges", f.wedge}});
                        }
                        row[ray ? "ray_count" : "closest_count"] = hits.size();
                    }
                }
                rows.push_back(row);
            }
            std::cout << rows.dump() << "\n";
        } else if (std::string(argv[1]) == "probe") {
            need(argc == 4, "probe SOURCE REQUEST_JSON");
            auto asset = read_glb(argv[2]);
            Source index(asset.scene);
            auto sha = sha256_file(argv[2]);
            std::ifstream in(argv[3]);
            J tests = J::parse(in), rows = J::array();
            // Retain just one material while probing a mesh with many sample points.
            int cached_material = -2;
            Paint texture;

            for (auto &req : tests) {
                int id = req.at("id");
                auto f = index.faces.at(id);
                if (req.contains("bary")) {
                    auto v = req.at("bary").get<std::array<double, 3>>();
                    V w(v.data());
                    if (cached_material != f.mat) {
                        texture = paint(asset, f.mat);
                        cached_material = f.mat;
                    }
                    UV uv;
                    auto rgba = shade(asset, f, w, texture, &uv);
                    rows.push_back({{"uv", vec(uv)},
                                    {"image_uv", vec(image_uv(texture, uv))},
                                    {"key", f.key(sha)},
                                    {"normal", vec(f.normal)},
                                    {"rgba_linear", vec(rgba)}});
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
