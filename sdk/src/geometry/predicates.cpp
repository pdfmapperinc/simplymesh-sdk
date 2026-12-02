#include "predicates.hpp"

#include <cmath>
#include <limits>

namespace assetopt::predicate {
namespace {
// Increasing-magnitude nonoverlapping expansions. Grow with Knuth TwoSum;
// obtain the exact binary64 product residual with IEEE fused multiply-add.
// All exact affine coordinates are multiples of 2^-298 and below 2^258.
// The degree-three predicates therefore stay inside binary64's exponent range.
using Expansion = std::vector<double>;
static_assert(std::numeric_limits<double>::is_iec559 && std::numeric_limits<float>::digits == 24);
int sign(double x) { return (x > 0) - (x < 0); }
void grow(Expansion &e, double q) {
    if (!q)
        return;
    std::size_t n = 0;
    for (double x : e) {
        const double s = q + x, v = s - q;
        const double residual = (q - (s - v)) + (x - v);
        if (residual)
            e[n++] = residual;
        q = s;
    }
    e.resize(n);
    if (q)
        e.push_back(q);
}
Expansion affine(Vec3 p, const Matrix &m, int axis) {
    Expansion e;
    for (int i = 0; i < 3; ++i)
        grow(e, double(p[i]) * m[axis + 4 * i]);
    grow(e, m[axis + 12]);
    return e;
}
Expansion coordinate(const Point &p, int axis) {
    if (!p.exact)
        return affine(p.local, *p.matrix, axis);
    return {p.value[axis]};
}
Expansion minus(Expansion a, const Expansion &b) {
    for (double x : b)
        grow(a, -x);
    return a;
}
Expansion delta(const Point &a, const Point &b, int axis) {
    return minus(coordinate(a, axis), coordinate(b, axis));
}
Expansion product(const Expansion &a, const Expansion &b) {
    Expansion out;
    for (double x : a)
        for (double y : b) {
            const double p = x * y;
            grow(out, std::fma(x, y, -p));
            grow(out, p);
        }
    return out;
}
int exact_sign(const Expansion &e) { return e.empty() ? 0 : sign(e.back()); }
constexpr double filter = 32 * std::numeric_limits<double>::epsilon();
bool identical(const Point &a, const Point &b) {
    return (a.matrix == b.matrix && a.local == b.local) || (a.exact && b.exact && a.value == b.value);
}
} // namespace
Point transform(Vec3 local, const Matrix &world) {
    Point p{{}, local, &world};
    for (int i = 0; i < 3; ++i) {
        const auto e = affine(local, world, i);
        p.value[i] = e.empty() ? 0 : e.back();
        p.exact &= e.size() <= 1;
    }
    return p;
}
int compare(const Point &a, const Point &b, int i) {
    if (a.exact && b.exact)
        return sign(a.value[i] - b.value[i]);
    return exact_sign(delta(a, b, i));
}
int orient2(const Point &a, const Point &b, const Point &c, int drop) {
    const int i = (drop + 1) % 3, j = (drop + 2) % 3;
    if (a.exact && b.exact && c.exact) {
        const double x = (a.value[i] - c.value[i]) * (b.value[j] - c.value[j]);
        const double y = (a.value[j] - c.value[j]) * (b.value[i] - c.value[i]);
        if (std::abs(x - y) > filter * (std::abs(x) + std::abs(y)) || (x == 0 && y == 0))
            return sign(x - y);
    }
    if (identical(a, b) || identical(b, c) || identical(a, c))
        return 0;
    return exact_sign(minus(product(delta(a, c, i), delta(b, c, j)), product(delta(a, c, j), delta(b, c, i))));
}
int orient3(const Point &a, const Point &b, const Point &c, const Point &d) {
    if (identical(a, d) || identical(b, d) || identical(c, d))
        return 0;
    if (a.exact && b.exact && c.exact && d.exact) {
        double det = 0, permanent = 0;
        for (int i = 0; i < 3; ++i) {
            const int j = (i + 1) % 3, k = (i + 2) % 3;
            const double x = (b.value[j] - d.value[j]) * (c.value[k] - d.value[k]);
            const double y = (b.value[k] - d.value[k]) * (c.value[j] - d.value[j]);
            const double t = a.value[i] - d.value[i];
            det += t * (x - y);
            permanent += std::abs(t) * (std::abs(x) + std::abs(y));
        }
        if (!permanent || std::abs(det) > filter * permanent)
            return sign(det);
    }
    Expansion det;
    for (int i = 0; i < 3; ++i) {
        const int j = (i + 1) % 3, k = (i + 2) % 3;
        auto minor = minus(product(delta(b, d, j), delta(c, d, k)), product(delta(b, d, k), delta(c, d, j)));
        for (double x : product(delta(a, d, i), minor))
            grow(det, x);
    }
    return exact_sign(det);
}
} // namespace assetopt::predicate
