#include "material.hpp"

namespace material {
J Face::key(const std::string &sha) const {
    return {{"snapshot", sha},        {"node", node},    {"mesh", mesh},
            {"primitive", prim},      {"triangle", tri}, {"ordered_wedges", wedge},
            {"component", component}, {"material", mat}};
}
// One 4K-face increment above the former 8192 ceiling admits the selected
// ~10K real meshes. The total includes every instance in the active scene.
static constexpr size_t max_index_faces = 12288;
Source::Source(const SceneAsset &scene) {
    for (const auto &instance : scene.instances) {
        Eigen::Map<const Eigen::Matrix4f> world(instance.world.data());
        double determinant = world.topLeftCorner<3, 3>().determinant();
        need(std::isfinite(determinant) && determinant != 0, "singular_instance");
        const auto &primitives = scene.meshes.at(instance.mesh).primitives;
        for (int k = 0; k < int(primitives.size()); ++k) {
            const auto &pr = primitives[k];
            need(pr.corners.size() / 3 <= max_index_faces - faces.size(), "source_face_limit");
            std::vector<int> parents(pr.corners.size() / 3);
            std::iota(parents.begin(), parents.end(), 0);
            auto root = [&](int i) {
                while (i != parents[i]) {
                    parents[i] = parents[parents[i]];
                    i = parents[i];
                }
                return i;
            };
            std::map<std::pair<Index, Index>, int> edges;
            for (size_t i = 0; i < pr.corners.size(); ++i) {
                auto key = std::minmax(pr.corners[i].vertex, pr.corners[i / 3 * 3 + (i + 1) % 3].vertex);
                auto [it, inserted] = edges.emplace(key, int(i / 3));
                if (!inserted)
                    parents[root(int(i / 3))] = root(it->second);
            }
            for (size_t c = 0; c < pr.corners.size(); c += 3) {
                need(faces.size() < max_index_faces, "source_face_limit");
                Face f{};
                f.component = root(int(c / 3));
                f.node = int(instance.node);
                f.mesh = int(instance.mesh);
                f.prim = k;
                f.tri = int(c / 3);
                f.mat = pr.material;
                for (int j = 0; j < 3; ++j) {
                    auto corner = pr.corners[c + j];
                    f.wedge[j] = corner.wedge;
                    f.vertex[j] = corner.vertex;
                    auto v = pr.positions.at(corner.vertex);
                    f.p[j] = (world.cast<double>() * Eigen::Vector4d(v[0], v[1], v[2], 1.)).head<3>();
                }
                auto cross = (f.p[1] - f.p[0]).cross(f.p[2] - f.p[0]);
                need(cross.norm() > 0 && cross.allFinite(), "degenerate_geometry");
                f.normal = cross.normalized() * (determinant < 0 ? -1. : 1.);
                f.h =
                    std::min({(f.p[1] - f.p[0]).norm(), (f.p[2] - f.p[0]).norm(), (f.p[2] - f.p[1]).norm()});
                lookup[{f.node, f.mesh, k, f.tri}] = int(faces.size());
                faces.push_back(f);
            }
        }
    }
    need(!faces.empty() && faces.size() <= max_index_faces, "source_face_limit");
    order.resize(faces.size());
    std::iota(order.begin(), order.end(), 0);
    build(0, int(order.size()));
}
int Source::build(int begin, int end) {
    Node node{};
    node.begin = begin;
    node.end = end;
    for (int i = begin; i < end; ++i)
        for (const V &p : faces[order[i]].p)
            node.bounds.extend(p);
    int here = int(nodes.size());
    nodes.push_back(node);
    if (end - begin <= 8)
        return here;
    int axis;
    node.bounds.sizes().maxCoeff(&axis);
    int mid = (begin + end) / 2;
    auto center = [&](int i) {
        const auto &p = faces[i].p;
        return p[0][axis] + p[1][axis] + p[2][axis];
    };
    std::nth_element(order.begin() + begin, order.begin() + mid, order.begin() + end,
                     [&](int a, int b) { return center(a) < center(b); });
    int left = build(begin, mid), right = build(mid, end);
    nodes[here].left = left;
    nodes[here].right = right;
    return here;
}
static V closest(const Face &f, const V &p) {
    V e = f.p[1] - f.p[0], g = f.p[2] - f.p[0], n = e.cross(g), v = p - f.p[0];
    double den = n.squaredNorm(), b = v.cross(g).dot(n) / den, c = e.cross(v).dot(n) / den;
    if (b >= 0 && c >= 0 && b + c <= 1)
        return {1 - b - c, b, c};
    double best = std::numeric_limits<double>::infinity();
    V out = V::Zero();
    for (int i = 0; i < 3; ++i) {
        int j = (i + 1) % 3;
        V edge = f.p[j] - f.p[i];
        double t = std::clamp((p - f.p[i]).dot(edge) / edge.squaredNorm(), 0., 1.);
        double d = (p - f.p[i] - t * edge).squaredNorm();
        if (d < best) {
            best = d;
            out.setZero();
            out[i] = 1 - t;
            out[j] = t;
        }
    }
    return out;
}
std::vector<Hit> Source::query(const V &p, const V &normal, double radius, bool rays) const {
    need(p.allFinite() && normal.allFinite() && radius > 0, "invalid_query");
    V n = normal.normalized();
    std::vector<Hit> hits;
    std::vector<int> stack{0};
    while (!stack.empty()) {
        const Node &nd = nodes[stack.back()];
        stack.pop_back();
        if (nd.bounds.squaredExteriorDistance(p) > radius * radius)
            continue;
        if (nd.left >= 0) {
            stack.push_back(nd.left);
            stack.push_back(nd.right);
            continue;
        }
        for (int j = nd.begin; j < nd.end; ++j) {
            int id = order[j];
            const Face &f = faces[id];
            V point = p;
            double t = 0;
            if (rays) {
                double den = n.dot(f.normal);
                if (std::abs(den) < 1e-12)
                    continue;
                t = (f.p[0] - p).dot(f.normal) / den;
                if (std::abs(t) > radius)
                    continue;
                point += t * n;
            }
            V w = closest(f, point);
            V q = w[0] * f.p[0] + w[1] * f.p[1] + w[2] * f.p[2];
            if (rays && (point - q).norm() > 1e-8 * f.h)
                continue;
            double d = rays ? t : (p - q).norm();
            if (std::abs(d) <= radius)
                hits.push_back({id, w, d, rays});
        }
    }
    std::sort(hits.begin(), hits.end(), [](const Hit &a, const Hit &b) {
        return std::pair(std::abs(a.distance), a.id) < std::pair(std::abs(b.distance), b.id);
    });
    return hits;
}
Mapping Source::map(const Face &target, const V &p, bool allowed, double *ray_ms) const {
    if (!allowed)
        return {"UNMAPPED", "no_authorized_source"};
    double cage = .30 * target.h;
    auto start = Clock::now();
    auto hits = query(p, target.normal, cage, true);
    if (ray_ms)
        *ray_ms += ms(start);
    std::vector<Hit> compatible;
    int opposite_id = -1;
    double opposite = std::numeric_limits<double>::infinity();
    for (auto hit : hits) {
        const auto &f = faces[hit.id];
        double dot = f.normal.dot(target.normal);
        if (dot < -.7 && std::abs(hit.distance) < opposite) {
            opposite = std::abs(hit.distance);
            opposite_id = hit.id;
        }
        if (f.node == target.node && f.mesh == target.mesh && f.prim == target.prim && f.mat == target.mat &&
            dot >= .85)
            compatible.push_back(hit);
    }
    if (compatible.empty())
        return {"UNMAPPED", "no_compatible_ray", {}, int(hits.size())};
    Hit best = compatible.front();
    if (std::abs(best.distance) > opposite * .8)
        return {"AMBIGUOUS", "opposite_sheet_in_cage", best, int(hits.size()), opposite_id};
    for (const auto &hit : hits) {
        if (hit.id == best.id)
            continue;
        const auto &other = faces[hit.id];
        const auto &first = faces[best.id];
        bool independent = other.node != first.node || other.mesh != first.mesh || other.prim != first.prim ||
                           other.component != first.component;
        if (independent && other.normal.dot(target.normal) >= .85)
            return {"AMBIGUOUS", "independent_codirected_sheet", best, int(hits.size()), hit.id};
    }
    for (size_t i = 1; i < compatible.size(); ++i) {
        Hit other = compatible[i];
        if (std::abs(other.distance) - std::abs(best.distance) > .04 * target.h)
            break;
        const auto &a = faces[best.id];
        const auto &b = faces[other.id];
        // Treat a shared edge as one hypothesis only on its same render wedges.
        bool same = std::abs(other.distance - best.distance) < 1e-8 * target.h;
        for (int c = 0; c < 3; ++c)
            if (best.weights[c] > 1e-7 &&
                std::find(b.wedge.begin(), b.wedge.end(), a.wedge[c]) == b.wedge.end())
                same = false;
        if (!same)
            return {"AMBIGUOUS", "competing_surface", best, int(hits.size()), other.id};
    }
    return {"PROJECTED", "compatible_bounded_ray", best, int(hits.size())};
}
} // namespace material
