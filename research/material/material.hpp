#pragma once
#include "assetopt/glb.hpp"
#include "content_identity.hpp"
#include <Eigen/Geometry>
#include <Eigen/SVD>
#include <algorithm>
#include <array>
#include <chrono>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <numeric>
#include <set>
#include <vector>

namespace material {
using namespace assetopt;
using V = Eigen::Vector3d;
using UV = Eigen::Vector2d;
using RGBA = Eigen::Vector4d;
using J = nlohmann::json;
using Clock = std::chrono::steady_clock;
inline double ms(Clock::time_point t) {
    return std::chrono::duration<double, std::milli>(Clock::now() - t).count();
}
inline void need(bool yes, const std::string &message) {
    if (!yes)
        throw InputError(message);
}
inline std::vector<double> vec(const auto &p) { return {p.data(), p.data() + p.size()}; }
struct Face {
    int node, mesh, prim, tri, mat, component;
    std::array<Index, 3> wedge, vertex;
    std::array<V, 3> p;
    V normal;
    double h;
    J key(const std::string &sha) const;
};
struct Hit {
    int id = -1;
    V weights = V::Zero();
    double distance = 0;
    bool ray = false;
};
struct Mapping {
    std::string status, reason;
    Hit hit{-1, V::Zero(), 0, false};
    int alternatives = 0, other = -1;
};
class Source {
    struct Node {
        Eigen::AlignedBox3d bounds;
        int begin, end, left = -1, right = -1;
    };
    std::vector<int> order;
    std::vector<Node> nodes;
    int build(int begin, int end);

  public:
    std::vector<Face> faces;
    std::map<std::array<int, 4>, int> lookup;
    explicit Source(const SceneAsset &scene);
    std::vector<Hit> query(const V &p, const V &n, double radius, bool rays) const;
    Mapping map(const Face &target, const V &p, bool allowed, double *ray_ms = nullptr) const;
};
struct Image {
    int w = 0, h = 0;
    std::vector<unsigned char> bytes;
};
struct Paint {
    Image image;
    int set = 0, wrapS = 10497, wrapT = 10497;
    bool nearest = false, linear_data = false;
    UV scale{1, 1}, offset{0, 0};
    double rotation = 0;
    RGBA factor = RGBA::Ones();
};
Paint paint(const GlbAsset &asset, int mat, bool linear_pbr = false);
Paint texture_binding(const GlbAsset &asset, const J &binding, bool linear_data);
UV image_uv(const Paint &paint, UV uv);
RGBA sample(const Paint &paint, UV uv);
RGBA shade(const GlbAsset &asset, const Face &f, const V &bary, const Paint &paint, UV *corner_uv = nullptr);
std::vector<std::byte> png(const Image &im);
inline double to_linear(double s) { return s <= .04045 ? s / 12.92 : std::pow((s + .055) / 1.055, 2.4); }
inline double srgb(double l) { return l <= .0031308 ? 12.92 * l : 1.055 * std::pow(l, 1. / 2.4) - .055; }
inline void weights_ok(const V &b) {
    need(b.allFinite() && std::abs(b.sum() - 1) < 1e-7 && b.minCoeff() >= -1e-7, "invalid_barycentric");
}
bool bake(const std::filesystem::path &source, const std::filesystem::path &target,
          const std::filesystem::path &directory, const J &plan);
} // namespace material
