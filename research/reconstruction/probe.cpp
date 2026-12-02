// Standalone research executable. The production SDK does not link CGAL.
#include <CGAL/Exact_predicates_inexact_constructions_kernel.h>
#include <CGAL/Polygon_mesh_processing/triangulate_hole.h>
#include <CGAL/Surface_mesh.h>
#include <CGAL/alpha_wrap_3.h>
#include <fstream>
#include <iomanip>
#include <iostream>

using Kernel = CGAL::Exact_predicates_inexact_constructions_kernel;
using Point = Kernel::Point_3;
using Face = std::array<std::size_t, 3>;

int main(int argc, char** argv) {
    try {
        if (argc != 4 && argc != 6) throw std::runtime_error("patch|wrap input output [alpha offset]");
        std::ifstream input(argv[2]);
        input.exceptions(std::ios::badbit | std::ios::failbit);
        std::size_t nv, nf;
        input >> nv >> nf;
        if (nv < 3 || nv > 100000 || nf > 200000) throw std::runtime_error("research input limit");
        std::vector<Point> points;
        for (std::size_t i=0; i<nv; ++i) {
            double x,y,z;
            input >> x >> y >> z;
            if (!std::isfinite(x) || !std::isfinite(y) || !std::isfinite(z)) throw std::runtime_error("invalid point");
            points.emplace_back(x,y,z);
        }
        std::ofstream output(argv[3]);
        output.exceptions(std::ios::badbit | std::ios::failbit);
        output << std::setprecision(17);
        if (std::string(argv[1])=="patch" && argc==4 && nf==0 && nv<=32) {
            std::vector<CGAL::Triple<int,int,int>> triangles;
            CGAL::Polygon_mesh_processing::triangulate_hole_polyline(points, std::back_inserter(triangles),
                CGAL::parameters::use_2d_constrained_delaunay_triangulation(true));
            if (triangles.size()!=nv-2) throw std::runtime_error("no complete disk triangulation");
            for (const auto& t:triangles) output << t.first << ' ' << t.second << ' ' << t.third << '\n';
        } else if (std::string(argv[1])=="wrap" && argc==6 && nf>0) {
            std::vector<Face> soup(nf);
            for (auto& f:soup) for(auto& v:f) {
                input >> v;
                if(v>=nv) throw std::runtime_error("invalid face");
            }
            double alpha=std::stod(argv[4]), offset=std::stod(argv[5]);
            if(!(alpha>0 && offset>0)) throw std::runtime_error("invalid length");
            CGAL::Surface_mesh<Point> mesh;
            CGAL::alpha_wrap_3(points, soup, alpha, offset, mesh);
            if(mesh.is_empty()) throw std::runtime_error("empty wrap");
            output << mesh.number_of_vertices() << ' ' << mesh.number_of_faces() << '\n';
            for(auto v:mesh.vertices()) output << mesh.point(v) << '\n';
            for(auto f:mesh.faces()) {
                for(auto v:CGAL::vertices_around_face(mesh.halfedge(f),mesh)) output << v.idx() << ' ';
                output << '\n';
            }
        } else throw std::runtime_error("unsupported experiment");
    } catch (const std::exception& e) {std::cerr << e.what() << '\n'; return 1;}
}
