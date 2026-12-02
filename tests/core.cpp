#include "assetopt/backend.hpp"
#include "assetopt/quality.hpp"
#include "assetopt/repair.hpp"

#include <iostream>
#include <cfenv>
#include "assetopt/intersections.hpp"
#include "assetopt/protection.hpp"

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

void test_conservative_repair() {
    using namespace assetopt;
    auto duplicate = square();
    duplicate.corners.push_back(duplicate.corners[1]);
    duplicate.corners.push_back(duplicate.corners[2]);
    duplicate.corners.push_back(duplicate.corners[0]);
    const auto analysis = analyze(duplicate);
    require(analysis.equivalent_faces.size() == 1, "cyclic equivalent duplicate not found");
    const auto repaired = repair_conservatively(duplicate, analysis);
    require(repaired.reference.corners.size() == 6 && duplicate.corners.size() == 9, "duplicate not removed safely");
    require(analyze(repaired.reference).uv_seam_edges == 1, "repair altered a UV seam");

    Primitive bow_tie;
    bow_tie.positions = {{0, 0, 0}, {1, 0, 0}, {0, 1, 0}, {-1, 0, 0}, {0, -1, 0}};
    bow_tie.corners = {{0, 0}, {1, 1}, {2, 2}, {0, 0}, {3, 3}, {4, 4}};
    bow_tie.wedge_count = 5;
    const auto split = repair_conservatively(bow_tie, analyze(bow_tie));
    require(split.reference.positions.size() == 6 && split.reference.wedge_count == 6, "bow-tie not split");
    require(analyze(split.reference).bow_ties.empty() && measure(split.reference).triangles == 2,
        "bow-tie split removed part of the surface");
}

void test_verified_gap() {
    using namespace assetopt;
    Primitive ring;
    ring.positions = {{-1, -1, 0}, {1, -1, 0}, {0, 1, 0},
                      {-100, -100, 0}, {100, -100, 0}, {0, 100, 0}};
    ring.wedge_count = ring.positions.size();
    for (Index i = 0; i < 3; ++i) {
        const Index next = (i + 1) % 3;
        for (const Index v : {next, i, i + 3, next, i + 3, next + 3}) ring.corners.push_back({v, v});
    }
    const auto analyzed = analyze(ring);
    require(analyzed.boundaries.size() == 2, "expected two distinct boundary loops");
    const auto untouched = repair_conservatively(ring, analyzed);
    require(untouched.reference.corners.size() == ring.corners.size(), "unverified loop was filled");
    const std::array gaps{VerifiedTriangleGap{{0, 1, 2}}};
    const auto patched = repair_conservatively(ring, analyzed, gaps);
    require(patched.reference.corners.size() == ring.corners.size() + 3, "verified small gap was not filled");
    require(patched.face_sources.back() == generated_face, "generated face has incorrect provenance");
    require(analyze(patched.reference).boundaries.size() == 1, "intentional outer opening was modified");
}

void test_intersection_budgets() {
    using namespace assetopt;
    Matrix identity{1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1};
    SceneAsset scene{{Mesh{{square()}}},{{0,0,identity,identity}},1};
    for (int i=0;i<3;++i) {
        IntersectionLimits limits;
        if (i==0) limits.faces=1;
        if (i==1) limits.pairs=0;
        if (i==2) limits.seconds=0;
        auto r=intersections(scene,nullptr,nullptr,nullptr,{},limits);
        require(!r.complete && !r.passed && r.report["status"]=="incomplete","budget did not fail closed");
    }
    int previous=std::fegetround();
    std::fesetround(FE_DOWNWARD);
    auto numeric=intersections(scene);
    std::fesetround(previous);
    require(!numeric.complete && numeric.report["numerically_ambiguous"]==true,"unsupported rounding hidden");
    int checkpoints=0;
    struct Cancel {};
    try {
        intersections(scene,nullptr,nullptr,nullptr,[&]{ if (++checkpoints==3) throw Cancel{}; });
    } catch (const Cancel&) { return; }
    throw std::runtime_error("spatial cancellation ignored");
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
        auto patch = square();
        assetopt::IntersectionAnalysis inventory;
        inventory.complete = true;
        inventory.findings[{{assetopt::FaceAddress{0,0,0,0},assetopt::FaceAddress{1,0,0,0}}}]="semantic_unknown/point_contact";
        const auto map=assetopt::protect_defects(patch,assetopt::analyze(patch),inventory,0,0,{11,14},false);
        require(map.report["protected_faces"]==1 && map.report["repaired_original_face_reason"][0][1]==11,
                "full finding catalog and source face required");
        test_corner_seam();
        test_intersection_budgets();
        test_independent_checks();
        test_conservative_repair();
        test_verified_gap();
        std::cout << "core tests passed\n";
        return 0;
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
