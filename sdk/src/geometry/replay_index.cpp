#include "assetopt/replay_index.hpp"
#include <algorithm>
#include <cfenv>
#include <numeric>

namespace assetopt {
namespace {
using Clock = std::chrono::steady_clock;
constexpr auto empty = std::numeric_limits<Index>::max();
double elapsed(Clock::time_point t) { return std::chrono::duration<double, std::milli>(Clock::now() - t).count(); }
Bounds unite(const Bounds &a, const Bounds &b) {
    Bounds box;
    for (int i = 0; i < 3; ++i) {
        box.min[i] = std::min(a.min[i], b.min[i]);
        box.max[i] = std::max(a.max[i], b.max[i]);
    }
    return box;
}
bool overlaps(const Bounds &a, const Bounds &b) {
    for (int i = 0; i < 3; ++i)
        if (a.max[i] < b.min[i] || b.max[i] < a.min[i])
            return false;
    return true;
}
} // namespace
ReplayIndex::ReplayIndex(const Primitive &p, std::span<const Index> components, ReplayCounters &stats,
                         std::function<void()> check, ReplayBudget budget)
    : positions_(p.positions), stats_(stats), checkpoint_(std::move(check)), budget_(budget),
      start_(Clock::now()) {
    poll();
    if (std::fegetround() != FE_TONEAREST)
        throw ReplayLimit{"unsupported_rounding_mode"};
    const auto n = p.corners.size() / 3;
    if (n > budget_.faces || n > empty / 2)
        throw ReplayLimit{"face_memory_limit"};
    if (!n || n != components.size() || p.corners.size() % 3)
        throw InputError("invalid replay primitive or components");
    slots_.reserve(n);
    nodes_.reserve(2 * n - 1);
    std::vector<Index> order(n);
    std::iota(order.begin(), order.end(), Index{});
    for (Index f = 0; f < n; ++f) {
        slots_.push_back({{p.corners[3 * f].vertex, p.corners[3 * f + 1].vertex, p.corners[3 * f + 2].vertex},
                          components[f],
                          empty});
    }
    build(order, 0, n, empty);
    stats_.index_bytes =
        slots_.capacity() * sizeof(Slot) + nodes_.capacity() * sizeof(Node) + order.capacity() * sizeof(Index);
    stats_.build_ms += elapsed(start_);
}
void ReplayIndex::poll() const {
    if (checkpoint_)
        checkpoint_();
    if (elapsed(start_) > budget_.seconds * 1000)
        throw ReplayLimit{"spatial_time_limit"};
}
Bounds ReplayIndex::bounds(FaceVertices t) const {
    Bounds b;
    for (auto v : t) {
        const auto &p = positions_[v];
        b.add({p[0], p[1], p[2]});
    }
    return b;
}
Index ReplayIndex::build(std::vector<Index> &order, std::size_t first, std::size_t last, Index parent) {
    const Index id = static_cast<Index>(nodes_.size());
    if (!(id % 512))
        poll();
    Bounds box;
    for (auto i = first; i < last; ++i)
        box = unite(box, bounds(slots_[order[i]].vertices));
    nodes_.push_back({box, parent, empty, empty, empty});
    if (last - first == 1) {
        nodes_[id].slot = order[first];
        slots_[order[first]].leaf = id;
        return id;
    }
    int axis = 0;
    for (int k = 1; k < 3; ++k)
        if (box.max[k] - box.min[k] > box.max[axis] - box.min[axis])
            axis = k;
    const auto mid = first + (last - first) / 2;
    auto center = [&](Index f) {
        const auto &t = slots_[f].vertices;
        return double(positions_[t[0]][axis]) + positions_[t[1]][axis] + positions_[t[2]][axis];
    };
    std::nth_element(order.begin() + first, order.begin() + mid, order.begin() + last,
                     [&](Index a, Index b) { return std::pair{center(a), a} < std::pair{center(b), b}; });
    nodes_[id].left = build(order, first, mid, id);
    nodes_[id].right = build(order, mid, last, id);
    return id;
}
std::vector<Index> ReplayIndex::query(const Bounds &box) const {
    std::vector<Index> found, stack{0};
    std::size_t visited = 0;
    while (!stack.empty()) {
        if (!(++visited % 256))
            poll();
        auto id = stack.back();
        stack.pop_back();
        const auto &n = nodes_[id];
        if (!overlaps(n.bounds, box))
            continue;
        if (n.slot != empty) {
            if (slots_[n.slot].live)
                found.push_back(n.slot);
        } else {
            stack.push_back(n.left);
            stack.push_back(n.right);
        }
    }
    return found;
}
LocalContact ReplayIndex::pair(FaceVertices a, Index ia, FaceVertices b, Index ib) {
    if (stats_.tests >= budget_.tests)
        throw ReplayLimit{"narrow_phase_limit"};
    if (!(++stats_.tests % 256))
        poll();
    auto t = Clock::now();
    auto hit = local_contact(positions_, a, b, slots_[ia].component == slots_[ib].component);
    stats_.narrow_ms += elapsed(t);
    return hit;
}
LocalContact ReplayIndex::assess(std::span<const FaceEdit> patch) {
    poll();
    for (auto it = patch.begin(); it != patch.end(); ++it) {
        if (it->slot >= slots_.size() || !slots_[it->slot].live ||
            std::find_if(patch.begin(), it, [&](const FaceEdit &e) { return e.slot == it->slot; }) != it)
            throw InputError("invalid or repeated replay face slot");
        if (!it->removed && std::ranges::any_of(it->after, [&](Index v) { return v >= positions_.size(); }))
            throw InputError("invalid replay vertex");
    }
    for (std::size_t i = 0; i < patch.size(); ++i) {
        auto &a = patch[i];
        if (a.removed)
            continue;
        const auto box = bounds(a.after);
        auto t = Clock::now();
        ++stats_.queries;
        auto hits = query(box);
        stats_.query_ms += elapsed(t);
        for (auto f : hits) {
            if (std::ranges::find(patch, f, &FaceEdit::slot) != patch.end())
                continue;
            auto hit = pair(a.after, a.slot, slots_[f].vertices, f);
            if (hit != LocalContact::allowed)
                return hit;
        }
        for (std::size_t j = 0; j < i; ++j) {
            const auto &b = patch[j];
            if (b.removed || !overlaps(box, bounds(b.after)))
                continue;
            auto hit = pair(a.after, a.slot, b.after, b.slot);
            if (hit != LocalContact::allowed)
                return hit;
        }
    }
    return LocalContact::allowed;
}
void ReplayIndex::apply(std::span<const FaceEdit> patch) noexcept {
    auto t = Clock::now();
    for (const auto &edit : patch) {
        auto &s = slots_[edit.slot];
        s.live = !edit.removed;
        s.vertices = edit.after;
        auto id = s.leaf;
        nodes_[id].bounds = edit.removed ? Bounds{} : bounds(edit.after);
        while ((id = nodes_[id].parent) != empty) {
            auto &n = nodes_[id];
            n.bounds = unite(nodes_[n.left].bounds, nodes_[n.right].bounds);
        }
        ++stats_.updates;
    }
    stats_.update_ms += elapsed(t);
}
} // namespace assetopt
