#pragma once
#include "assetopt/scene.hpp"

namespace assetopt::predicate {
using XYZ = std::array<double, 3>;
// Exact represented world point = affine image of a binary32 vertex under a binary32 matrix.
struct Point {
    XYZ value{};
    Vec3 local{};
    const Matrix *matrix{};
    bool exact{true};
};
Point transform(Vec3 local, const Matrix &world);
int compare(const Point &a, const Point &b, int axis);
int orient2(const Point &a, const Point &b, const Point &c, int drop);
int orient3(const Point &a, const Point &b, const Point &c, const Point &d);
} // namespace assetopt::predicate
