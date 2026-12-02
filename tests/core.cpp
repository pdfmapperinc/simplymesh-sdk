#include "assetopt/backend.hpp"
#include "assetopt/quality.hpp"

#include <iostream>

namespace {

void require(bool condition, const char* message) {
    if (!condition) throw std::runtime_error(message);
}

assetopt::Primitive square() {
    using namespace assetopt;
    return {
        {{0, 0, 0}, {1, 0, 0}, {0, 1, 0}, {1, 1, 0}},
        {{0, 0}, {1, 1}, {2, 2}, {1, 3}, {3, 4}, {2, 5}},
        {{"TEXCOORD_0", 2, {{0, 0, 0, 0}, {0.4f, 0, 0, 0}, {0, 1, 0, 0},
                            {0.6f, 0, 0, 0}, {1, 1, 0, 0}, {0.6f, 1, 0, 0}}}},
        6, 0,
    };
}

void test_corner_seam() {
    const auto mesh = square();
    const auto stats = assetopt::measure(mesh);
    require(stats.topology_vertices == 4 && stats.render_vertices == 6, "corner UV seam split was not preserved");
    require(stats.boundary_edges == 4 && stats.components == 1, "UV seam was treated as an open boundary");
    const auto result = assetopt::cpu_backend().simplify(mesh, 1, 0.1f);
    require(result.primitive.corners.size() == mesh.corners.size(), "protected boundary was simplified");
}

void test_independent_checks() {
    const auto source = square();
    auto modified = source;
    for (auto& uv : modified.attributes.front().values) uv[0] += 0.5f;
    const auto quality = assetopt::compare(source, modified, {0.001, 0.002});
    require(quality.samples >= 4096 && quality.p95 < 1e-9, "unchanged geometry has unexpected error");
    require(quality.uv_p95 > 0.4 && !quality.violations.empty(), "altered UVs passed");
    modified = source;
    modified.positions[0][2] = 1.0f;
    const auto moved = assetopt::compare(source, modified, {0.001, 0.002});
    require(moved.maximum > 0.5 && !moved.violations.empty(), "changed boundary and surface passed");
    modified = source;
    modified.corners.front().vertex = 500;
    try {
        assetopt::measure(modified);
    } catch (const assetopt::InputError&) {
        return;
    }
    throw std::runtime_error("invalid geometry index passed");
}

}

int main() {
    try {
        test_corner_seam();
        test_independent_checks();
        std::cout << "core tests passed\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
