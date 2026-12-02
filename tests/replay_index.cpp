#include "assetopt/replay_index.hpp"
#include "assetopt/intersections.hpp"
#include "assetopt/backend.hpp"
#include "assetopt/glb.hpp"
#include "assetopt/topology.hpp"

#include <algorithm>
#include <iostream>
#include <optional>

using namespace assetopt;
namespace {
void check(bool value) {
    if (!value)
        throw std::runtime_error("replay index regression");
}
Bounds box(const Primitive &p, FaceVertices f) {
    Bounds b;
    for (auto id : f) {
        const auto v = p.positions.at(id);
        b.add({v[0], v[1], v[2]});
    }
    return b;
}
bool intersects_box(const Bounds &a, const Bounds &b) {
    for (int k = 0; k < 3; ++k)
        if (a.min[k] > b.max[k] || b.min[k] > a.max[k])
            return false;
    return true;
}
void run() {
    Primitive p;
    p.positions = {{0, 0, 0},  {4, 0, 0},  {0, 4, 0},  {1, 1, -1}, {1, 1, 1},  {2, 1, 0}, {10, 0, 0},
                   {14, 0, 0}, {10, 4, 0}, {20, 0, 0}, {24, 0, 0}, {20, 4, 0}, {0, 0, 2}, {0, -1, 1}};
    const FaceVertices base{0, 1, 2}, crossing{3, 4, 5}, far{6, 7, 8}, farther{9, 10, 11};
    for (auto f : {base, far, farther})
        for (auto v : f)
            p.corners.push_back({v, v});
    p.wedge_count = p.positions.size();
    check(local_contact(p.positions, base, {0, 1, 12}, true) == LocalContact::allowed);
    check(local_contact(p.positions, base, {0, 12, 13}, true) == LocalContact::allowed);
    check(local_contact(p.positions, base, {0, 1, 5}, true) == LocalContact::forbidden);
    check(local_contact(p.positions, base, {0, 3, 4}, true) == LocalContact::forbidden);
    const std::array<Index, 3> components{0, 1, 2};
    ReplayCounters counters;
    bool cancel = false;
    ReplayIndex index(p, components, counters, [&] {
        if (cancel)
            throw InputError("cancelled");
    });
    std::vector<std::optional<FaceVertices>> live{base, far, farther};
    auto oracle = [&] {
        for (int x = -2; x < 26; ++x) {
            Bounds b;
            b.add({double(x), -1, -1});
            b.add({double(x + 2), 2, 2});
            auto hits = index.query(b);
            std::ranges::sort(hits);
            std::vector<Index> expected;
            for (Index k = 0; k < live.size(); ++k)
                if (live[k] && intersects_box(box(p, *live[k]), b))
                    expected.push_back(k);
            check(hits == expected);
        }
    };
    oracle();
    auto test = [&](std::initializer_list<FaceEdit> edits, LocalContact expected) {
        std::span<const FaceEdit> patch(edits.begin(), edits.size());
        check(index.assess(patch) == expected);
        auto after = live;
        for (auto e : patch)
            after.at(e.slot) = e.removed ? std::nullopt : std::optional(e.after);
        Primitive q = p;
        q.corners.clear();
        for (auto f : after)
            if (f)
                for (auto v : *f)
                    q.corners.push_back({v, v});
        Matrix m{1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1};
        SceneAsset scene{{Mesh{{q}}}, {{0, 0, m, m}}};
        const auto full = intersections(scene);
        check(full.complete && full.findings.empty() == (expected == LocalContact::allowed));
        if (expected == LocalContact::allowed) {
            index.apply(patch);
            live = after;
        }
        oracle();
    };
    test({{1, crossing, false}}, LocalContact::uncertain); // remote unchanged surface
    test({{0, far, true}, {1, base, false}, {2, crossing, false}}, LocalContact::uncertain); // changed vs changed
    test({{0, far, true}, {1, base, false}}, LocalContact::allowed);
    test({{2, crossing, false}}, LocalContact::uncertain);
    test({{1, far, false}, {2, base, false}}, LocalContact::allowed);
    test({{1, crossing, false}}, LocalContact::uncertain);
    check(counters.updates == 4);
    const std::array<FaceEdit, 1> edit{{{1, crossing, false}}};
    cancel = true;
    try {
        index.assess(edit);
        check(false);
    } catch (const InputError &) {
    }
    oracle();
    for (auto budget : {ReplayBudget{2, 1, 30}, ReplayBudget{3, 0, 30}, ReplayBudget{3, 100, 0}}) {
        ReplayCounters c;
        try {
            ReplayIndex bounded(p, components, c, {}, budget);
            bounded.assess(edit);
            check(false);
        } catch (const ReplayLimit &l) {
            const std::string expected = budget.faces < 3    ? "face_memory_limit"
                                         : budget.tests == 0 ? "narrow_phase_limit"
                                                             : "spatial_time_limit";
            check(l.reason == expected);
        }
        check(c.updates == 0);
    }
}
} // namespace
// Fixed proposal budget for a paired experiment on the generated two-skin mesh.
void shell(const char* path) {
    const auto source=read_glb(path).scene;
    const auto& p=source.meshes.at(0).primitives.at(0);
    const auto topology=analyze(p);
    const auto baseline=intersections(source);
    check(baseline.complete && baseline.findings.empty());
    for(bool guard:{false,true}) {
        ReplayOptions options;
        options.components=topology.face_component;
        options.local_guard=guard;
        SimplificationTuning tuning;
        tuning.guarded_replay=true;
        tuning.replay_options=&options;
        const auto candidate=cpu_backend().simplify(p,1148,0.002f,tuning);
        auto scene=source;
        scene.meshes[0].primitives[0]=candidate.primitive;
        FaceOrigins lineage{{candidate.face_origins}};
        const auto full=intersections(scene,&source,&baseline,&lineage);
        check(full.complete && candidate.guarded_collapses>0);
        if(guard) check(full.passed && candidate.replay.intersections>0);
        else check(!full.passed && candidate.replay.tests==0);
        std::cout<<nlohmann::json{{"guard",guard},{"budget",1148},{"triangles",candidate.primitive.corners.size()/3},
          {"accepted_moves",candidate.guarded_collapses},{"locally_blocked",candidate.replay.intersections},
          {"new_forbidden",full.report.at("new_forbidden")},{"new_uncertain",full.report.at("new_uncertain")}}.dump()<<'\n';
    }
}
int main(int argc, char** argv) {
    try {
        if(argc==2) shell(argv[1]);
        else run();
    } catch (const std::exception &e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
