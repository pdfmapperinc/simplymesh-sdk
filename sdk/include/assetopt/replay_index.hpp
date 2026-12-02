#pragma once
#include "assetopt/scene.hpp"

#include <chrono>
#include <functional>
#include <span>

namespace assetopt {
using FaceVertices = std::array<Index, 3>;
enum class LocalContact { allowed, forbidden, uncertain, degenerate };
bool invertible_instance(const Matrix &m);
LocalContact local_contact(const std::vector<Vec3> &positions, FaceVertices a, FaceVertices b,
                           bool same_component);

struct FaceEdit {
    Index slot;
    FaceVertices after;
    bool removed;
};
struct ReplayCounters {
    std::size_t proposed{}, accepted{}, reconsidered{}, link{}, nonmanifold{}, valence{}, protection{}, inversion{},
        degenerate{}, plane{}, intersections{}, uncertain{}, provenance{}, obsolete{}, queries{}, tests{},
        updates{};
    double build_ms{}, query_ms{}, narrow_ms{}, update_ms{}, total_ms{};
    std::size_t index_bytes{};
    std::string stop;
};
struct ReplayBudget {
    std::size_t faces = 300000, tests = 8000000;
    double seconds = 30;
};
struct ReplayLimit {
    const char *reason;
};

// In one primitive under a common invertible transform, local AABBs and exact
// local predicates suffice. Stable leaf slots let the tree refit without reallocating.
class ReplayIndex {
  public:
    ReplayIndex(const Primitive &p, std::span<const Index> components, ReplayCounters &stats,
                std::function<void()> checkpoint = {}, ReplayBudget budget = {});
    std::vector<Index> query(const Bounds &box) const;
    LocalContact assess(std::span<const FaceEdit> patch);
    void apply(std::span<const FaceEdit> approved) noexcept;
    void poll() const;

  private:
    struct Slot {
        FaceVertices vertices;
        Index component, leaf;
        bool live = true;
    };
    struct Node {
        Bounds bounds;
        Index parent, left, right, slot;
    };
    const std::vector<Vec3> &positions_;
    std::vector<Slot> slots_;
    std::vector<Node> nodes_;
    ReplayCounters &stats_;
    std::function<void()> checkpoint_;
    ReplayBudget budget_;
    std::chrono::steady_clock::time_point start_;
    Bounds bounds(FaceVertices vertices) const;
    Index build(std::vector<Index> &order, std::size_t first, std::size_t last, Index parent);
    LocalContact pair(FaceVertices a, Index ia, FaceVertices b, Index ib);
};
} // namespace assetopt
