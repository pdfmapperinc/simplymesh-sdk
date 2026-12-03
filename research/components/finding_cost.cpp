// Measure allocator requests of an equivalent standard-library map on a bounded
// sample. String capacity is accounted separately; allocator bookkeeping and
// process RSS are different measures.
#include "assetopt/glb.hpp"
#include "assetopt/intersections.hpp"
#include <iostream>
#include <memory>
using namespace assetopt;
namespace {
struct Count {
  std::size_t bytes{};
};
template <class T> struct CountAlloc {
  using value_type = T;
  Count *counter;
  explicit CountAlloc(Count &c) : counter(&c) {}
  template <class U>
  CountAlloc(const CountAlloc<U> &other) : counter(other.counter) {}
  T *allocate(std::size_t n) {
    auto p = std::allocator<T>{}.allocate(n);
    counter->bytes += n * sizeof(T);
    return p;
  }
  void deallocate(T *p, std::size_t n) { std::allocator<T>{}.deallocate(p, n); }
  template <class U> bool operator==(const CountAlloc<U> &a) const noexcept {
    return counter == a.counter;
  }
};
} // namespace
#ifdef _WIN32
int wmain(int argc, wchar_t **argv) {
#else
int main(int argc, char **argv) {
#endif
  if (argc != 2)
    return 2;
  try {
    IntersectionLimits budget;
    budget.findings = 512;
    auto source = read_glb(argv[1]);
    auto scan =
        intersections(source.scene, nullptr, nullptr, nullptr, {}, budget);
    Count cost{};
    using Entry = std::pair<const FacePair, std::string>;
    std::map<FacePair, std::string, std::less<FacePair>, CountAlloc<Entry>>
        model{std::less<FacePair>{}, CountAlloc<Entry>{cost}};
    const auto empty = cost.bytes;
    size_t dynamic = 0;
    for (const auto &e : scan.findings) {
      model.insert(e);
      const auto &s = e.second;
      const auto object = reinterpret_cast<std::uintptr_t>(&s);
      const auto ptr = reinterpret_cast<std::uintptr_t>(s.data());
      if (ptr < object || ptr >= object + sizeof(s))
        dynamic += s.capacity() + 1;
    }
    nlohmann::json j = {{"scan", scan.report},
                        {"map_node_requested_bytes", cost.bytes - empty},
                        {"empty_map_allocation", empty},
                        {"retained", model.size()},
                        {"map_value_bytes", sizeof(Entry)},
                        {"out_of_line_string_capacity_bytes", dynamic},
                        {"bounds_payload_bytes", model.size() * sizeof(Bounds)},
                        {"coverage_object_bytes", sizeof(FindingCoverage)}};
    j["scan"].erase("details");
    j["scan"].erase("representatives");
    std::cout << j.dump(1) << "\n";
  } catch (const std::exception &e) {
    std::cerr << e.what() << '\n';
    return 4;
  }
}
