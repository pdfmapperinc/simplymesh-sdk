// Local research adapter for libigl 2.6.0. Points and meshes share a source frame.
#include <cassert>
#include <igl/marching_cubes.h>
#include <igl/point_mesh_squared_distance.h>
#include <igl/winding_number.h>
#include <algorithm>
#include <cmath>
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>

int count(int limit) {
    int n;
    std::cin >> n;
    if (n < 1 || n > limit) throw std::runtime_error("invalid input size");
    return n;
}

Eigen::MatrixXd points(int n) {
    Eigen::MatrixXd result(n, 3);
    for (int i = 0; i < n; ++i)
        for (int j = 0; j < 3; ++j) std::cin >> result(i,j);
    if (!result.allFinite()) throw std::runtime_error("nonfinite coordinate");
    return result;
}

int main(int argc, char** argv) {
    try {
        std::cin.exceptions(std::ios::failbit | std::ios::badbit);
        std::cout << std::setprecision(17);
        if (argc != 2) throw std::runtime_error("expected field, winding or extract");
        const std::string mode = argv[1];
        if (mode == "extract") {
            int nx = count(64), ny = count(64), nz = count(64);
            const int n = nx*ny*nz;
            const auto grid = points(n);
            Eigen::VectorXd phi(n);
            for (int i = 0; i < n; ++i) std::cin >> phi(i);
            if (!phi.allFinite()) throw std::runtime_error("nonfinite grid");
            Eigen::MatrixXd vertices;
            Eigen::MatrixXi faces;
            igl::marching_cubes(phi, grid, nx, ny, nz, 0., vertices, faces);
            std::cout << vertices.rows() << ' ' << faces.rows() << '\n'
                      << vertices << '\n' << faces << '\n';
        } else if (mode == "field" || mode == "winding") {
            int nv = count(250000), nf = count(500000), nq = count(300000);
            const auto vertices = points(nv);
            Eigen::MatrixXi faces(nf,3);
            for (int i = 0; i < nf; ++i)
                for (int j = 0; j < 3; ++j) std::cin >> faces(i,j);
            if (faces.minCoeff() < 0 || faces.maxCoeff() >= nv) throw std::runtime_error("face index");
            const auto queries = points(nq);
            Eigen::VectorXd winding;
            igl::winding_number(vertices, faces, queries, winding);
            if (!winding.allFinite()) throw std::runtime_error("nonfinite winding");
            if (mode == "winding") std::cout << winding << '\n';
            else {
                Eigen::VectorXd sq;
                Eigen::VectorXi ids;
                Eigen::MatrixXd closest;
                igl::point_mesh_squared_distance(queries, vertices, faces, sq, ids, closest);
                if (!sq.allFinite()) throw std::runtime_error("nonfinite distance");
                for (int i = 0; i < nq; ++i)
                    std::cout << winding(i) << ' ' << std::sqrt(std::max(0.,sq(i))) << '\n';
            }
        } else throw std::runtime_error("unknown mode");
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 2;
    }
}
