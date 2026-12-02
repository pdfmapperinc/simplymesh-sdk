#include "assetopt/quality.hpp"

#include <algorithm>
#include <cmath>
#include <numbers>
#include <numeric>
#include <span>

namespace assetopt {
namespace {

using Point = std::array<double, 3>;

Point as_point(const Vec3& p) { return {p[0], p[1], p[2]}; }

Point difference(const Point& a, const Point& b) { return {a[0] - b[0], a[1] - b[1], a[2] - b[2]}; }

double dot(const Point& a, const Point& b) { return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]; }

Point cross(const Point& a, const Point& b) {
    return {a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]};
}

Point interpolate(const std::array<Point, 3>& v, const Point& weights) {
    Point p{};
    for (std::size_t i = 0; i < 3; ++i) {
        for (std::size_t j = 0; j < 3; ++j) p[j] += v[i][j] * weights[i];
    }
    return p;
}

struct Face {
    std::array<Point, 3> points;
    Point centroid;
    Point normal;
    double area;
    std::size_t corner_offset;
};

struct Closest {
    double distance2{std::numeric_limits<double>::infinity()};
    std::size_t triangle{};
    Point weights{};
};

Point closest_weights(const Face& face, const Point& p) {
    const auto& [a, b, c] = face.points;
    const auto ab = difference(b, a);
    const auto ac = difference(c, a);
    const auto ap = difference(p, a);
    const auto bp = difference(p, b);
    const auto cp = difference(p, c);
    const double d1 = dot(ab, ap), d2 = dot(ac, ap), d3 = dot(ab, bp);
    const double d4 = dot(ac, bp), d5 = dot(ab, cp), d6 = dot(ac, cp);
    if (d1 <= 0 && d2 <= 0) return {1, 0, 0};
    if (d3 >= 0 && d4 <= d3) return {0, 1, 0};
    if (d6 >= 0 && d5 <= d6) return {0, 0, 1};
    const double vc = d1 * d4 - d3 * d2;
    if (vc <= 0 && d1 >= 0 && d3 <= 0) {
        const double v = d1 / (d1 - d3);
        return {1 - v, v, 0};
    }
    const double vb = d5 * d2 - d1 * d6;
    if (vb <= 0 && d2 >= 0 && d6 <= 0) {
        const double w = d2 / (d2 - d6);
        return {1 - w, 0, w};
    }
    const double va = d3 * d6 - d5 * d4;
    if (va <= 0 && d4 - d3 >= 0 && d5 - d6 >= 0) {
        const double w = (d4 - d3) / (d4 - d3 + d5 - d6);
        return {0, 1 - w, w};
    }
    const double inv = 1 / (va + vb + vc);
    const double v = vb * inv, w = vc * inv;
    return {1 - v - w, v, w};
}

double bounds_distance2(const Bounds& bounds, const Point& p) {
    double result = 0;
    for (std::size_t i = 0; i < 3; ++i) {
        const double d = std::max({bounds.min[i] - p[i], p[i] - bounds.max[i], 0.0});
        result += d * d;
    }
    return result;
}

class Surface {
public:
    Surface(const Primitive& primitive, double diameter) : primitive_(primitive) {
        double cumulative = 0;
        for (std::size_t i = 0; i < primitive.corners.size(); i += 3) {
            Face face{};
            for (std::size_t j = 0; j < 3; ++j) {
                face.points[j] = as_point(primitive.positions[primitive.corners[i + j].vertex]);
            }
            face.centroid = interpolate(face.points, {1.0 / 3, 1.0 / 3, 1.0 / 3});
            face.normal = cross(difference(face.points[1], face.points[0]), difference(face.points[2], face.points[0]));
            face.area = std::sqrt(dot(face.normal, face.normal)) * 0.5;
            if (face.area * 2 <= diameter * diameter * 1e-14) continue;
            face.corner_offset = i;
            cumulative += face.area;
            area_cdf_.push_back(cumulative);
            faces_.push_back(face);
        }
        order_.resize(faces_.size());
        std::iota(order_.begin(), order_.end(), std::size_t{0});
        build(0, order_.size());
    }

    const Primitive& primitive() const { return primitive_; }
    const Face& face(std::size_t i) const { return faces_[i]; }
    std::size_t face_count() const { return faces_.size(); }

    std::size_t sample_face(double area_fraction) const {
        return static_cast<std::size_t>(
            std::ranges::lower_bound(area_cdf_, area_fraction * area_cdf_.back()) - area_cdf_.begin());
    }

    Closest closest(const Point& point) const {
        Closest result;
        query(0, point, result);
        return result;
    }

    Point sample_attribute(const AttributeStream& stream, std::size_t face_index, const Point& weights) const {
        std::array<Point, 3> values{};
        for (std::size_t j = 0; j < 3; ++j) {
            const auto& a = stream.values[primitive_.corners[faces_[face_index].corner_offset + j].wedge];
            values[j] = {a[0], a[1], a[2]};
        }
        return interpolate(values, weights);
    }

private:
    struct Node {
        Bounds bounds;
        std::size_t begin{}, end{}, left{}, right{};
    };

    std::size_t build(std::size_t begin, std::size_t end) {
        const auto id = nodes_.size();
        Node node{};
        node.begin = begin;
        node.end = end;
        for (std::size_t i = begin; i < end; ++i) {
            for (const auto& p : faces_[order_[i]].points) node.bounds.add(p);
        }
        nodes_.push_back(node);
        if (end - begin <= 8) return id;
        std::size_t axis = 0;
        for (std::size_t j = 1; j < 3; ++j) {
            if (node.bounds.max[j] - node.bounds.min[j] > node.bounds.max[axis] - node.bounds.min[axis]) axis = j;
        }
        const auto mid = begin + (end - begin) / 2;
        std::nth_element(order_.begin() + begin, order_.begin() + mid, order_.begin() + end,
            [&](std::size_t a, std::size_t b) {
                const double ca = faces_[a].centroid[axis], cb = faces_[b].centroid[axis];
                return ca == cb ? a < b : ca < cb;
            });
        const auto left = build(begin, mid);
        const auto right = build(mid, end);
        nodes_[id].left = left;
        nodes_[id].right = right;
        return id;
    }

    void query(std::size_t id, const Point& p, Closest& best) const {
        const auto& node = nodes_[id];
        if (bounds_distance2(node.bounds, p) > best.distance2) return;
        if (node.left) {
            const bool left_first = bounds_distance2(nodes_[node.left].bounds, p) <=
                bounds_distance2(nodes_[node.right].bounds, p);
            query(left_first ? node.left : node.right, p, best);
            query(left_first ? node.right : node.left, p, best);
            return;
        }
        for (std::size_t i = node.begin; i < node.end; ++i) {
            const auto index = order_[i];
            const auto& face = faces_[index];
            const auto weights = closest_weights(face, p);
            const auto difference_to_face = difference(p, interpolate(face.points, weights));
            const auto d2 = dot(difference_to_face, difference_to_face);
            if (d2 < best.distance2 || (d2 == best.distance2 && index < best.triangle)) {
                best = {d2, index, weights};
            }
        }
    }

    const Primitive& primitive_;
    std::vector<Face> faces_;
    std::vector<double> area_cdf_;
    std::vector<std::size_t> order_;
    std::vector<Node> nodes_;
};

double percentile(std::span<double> values, double fraction) {
    const auto index = static_cast<std::size_t>(std::ceil(fraction * values.size())) - 1;
    std::ranges::nth_element(values, values.begin() + index);
    return values[index];
}

struct Samples {
    std::vector<double> distances;
    std::vector<double> uv;
    std::vector<double> normals;
    std::size_t extra{};
    double max{};
};

void sample(const Surface& from, const Surface& to, double diagonal, Samples& samples) {
    constexpr std::size_t surface_sample_count = 2048;
    constexpr std::size_t corner_sample_count = 1024;
    std::vector<std::pair<const AttributeStream*, const AttributeStream*>> uv;
    for (const auto& attr : from.primitive().attributes) {
        if (attr.semantic.starts_with("TEXCOORD_")) {
            if (auto* target = to.primitive().attribute(attr.semantic)) uv.emplace_back(&attr, target);
        }
    }
    const auto* normal_from = from.primitive().attribute("NORMAL");
    const auto* normal_to = to.primitive().attribute("NORMAL");
    for (std::size_t i = 0; i < surface_sample_count; ++i) {
        const auto triangle = from.sample_face((i + 0.5) / surface_sample_count);
        const double u = std::sqrt(((i * 151 % surface_sample_count) + 0.5) / surface_sample_count);
        const double v = ((i * 361 % surface_sample_count) + 0.5) / surface_sample_count;
        const Point weights{1 - u, u * (1 - v), u * v};
        const auto closest = to.closest(interpolate(from.face(triangle).points, weights));
        const double distance = std::sqrt(closest.distance2) / diagonal;
        samples.distances.push_back(distance);
        samples.max = std::max(samples.max, distance);

        if (!uv.empty()) {
            double max_uv = 0;
            for (const auto& [a, b] : uv) {
                const auto delta = difference(from.sample_attribute(*a, triangle, weights),
                    to.sample_attribute(*b, closest.triangle, closest.weights));
                const auto scale = std::max(a->uv_error_scale, b->uv_error_scale);
                max_uv = std::max(max_uv, std::hypot(delta[0], delta[1]) * scale);
            }
            samples.uv.push_back(max_uv);
        }
        const auto a = normal_from ? from.sample_attribute(*normal_from, triangle, weights) : from.face(triangle).normal;
        const auto b = normal_to ? to.sample_attribute(*normal_to, closest.triangle, closest.weights) :
                                   to.face(closest.triangle).normal;
        const double divisor = std::sqrt(dot(a, a) * dot(b, b));
        const double cosine = divisor == 0 ? -1.0 : std::clamp(dot(a, b) / divisor, -1.0, 1.0);
        samples.normals.push_back(std::acos(cosine) * (180.0 / std::numbers::pi));
    }
    const auto count = std::min(from.face_count() * 3, corner_sample_count);
    for (std::size_t i = 0; i < count; ++i) {
        const auto corner = i * from.face_count() * 3 / count;
        const auto hit = to.closest(from.face(corner / 3).points[corner % 3]);
        samples.max = std::max(samples.max, std::sqrt(hit.distance2) / diagonal);
    }
    samples.extra += count;
}

using Segment = std::array<Vec3, 2>;

std::vector<Segment> boundary(const Primitive& primitive) {
    std::vector<Segment> edges;
    for (const auto& [edge, use] : edge_incidence(primitive)) {
        if (use.count != 1) continue;
        auto a = primitive.positions[edge.first];
        auto b = primitive.positions[edge.second];
        if (b < a) std::swap(a, b);
        edges.push_back({a, b});
    }
    std::ranges::sort(edges);
    return edges;
}

}

QualityMetrics compare(const Primitive& reference, const Primitive& candidate, const QualityLimits& limits) {
    const auto before = measure(reference);
    const auto after = measure(candidate);
    QualityMetrics result;
    auto& violations = result.violations;
    if (before.components != after.components) violations.emplace_back("component_count_changed");
    if (after.nonmanifold_edges > before.nonmanifold_edges) violations.emplace_back("nonmanifold_edges_added");
    if (after.inconsistent_winding_edges > before.inconsistent_winding_edges) violations.emplace_back("winding_conflicts_added");
    if (boundary(reference) != boundary(candidate)) violations.emplace_back("boundary_edges_changed");
    if (after.degenerate_triangles > before.degenerate_triangles) violations.emplace_back("degenerate_faces_added");
    if (after.degenerate_uv_triangles > before.degenerate_uv_triangles) violations.emplace_back("degenerate_uvs_added");
    if (reference.material != candidate.material) violations.emplace_back("material_changed");
    if (reference.attributes.size() != candidate.attributes.size() ||
        !std::ranges::equal(reference.attributes, candidate.attributes, [](const auto& a, const auto& b) {
            return a.semantic == b.semantic && a.width == b.width;
        })) violations.emplace_back("attribute_layout_changed");

    const double diagonal = before.bounds.diagonal();
    if (diagonal == 0 || before.triangles == before.degenerate_triangles ||
        after.triangles == after.degenerate_triangles) {
        violations.emplace_back("invalid_surface_for_distance_sampling");
        return result;
    }
    for (std::size_t i = 0; i < 3; ++i) {
        result.bounds_delta = std::max({result.bounds_delta,
            std::abs(before.bounds.min[i] - after.bounds.min[i]) / diagonal,
            std::abs(before.bounds.max[i] - after.bounds.max[i]) / diagonal});
    }
    if (result.bounds_delta > limits.maximum) violations.emplace_back("bounds_changed");

    const Surface from(reference, diagonal), to(candidate, after.bounds.diagonal());
    Samples samples;
    sample(from, to, diagonal, samples);
    const auto directional_split = samples.distances.size();
    sample(to, from, diagonal, samples);
    const std::span distances(samples.distances);
    result.directional_p95 = {percentile(distances.first(directional_split), 0.95),
                              percentile(distances.subspan(directional_split), 0.95)};
    result.samples = samples.distances.size() + samples.extra;
    result.maximum = samples.max;
    const double sum_squared = std::inner_product(samples.distances.begin(), samples.distances.end(),
                                                   samples.distances.begin(), 0.0);
    result.rms = std::sqrt(sum_squared / samples.distances.size());
    result.p95 = percentile(samples.distances, 0.95);
    result.p99 = percentile(samples.distances, 0.99);
    result.has_uv = !samples.uv.empty();
    if (result.has_uv) result.uv_p95 = percentile(samples.uv, 0.95);
    result.has_normals = !samples.normals.empty();
    result.normal_p95_degrees = percentile(samples.normals, 0.95);
    if (result.p95 > limits.p95) violations.emplace_back("surface_p95_budget_exceeded");
    if (result.maximum > limits.maximum) violations.emplace_back("sampled_max_budget_exceeded");
    if (result.has_uv && result.uv_p95 > limits.uv_p95) violations.emplace_back("uv_p95_budget_exceeded");
    if (result.normal_p95_degrees > limits.normal_p95_degrees) violations.emplace_back("normal_p95_budget_exceeded");
    return result;
}

}
