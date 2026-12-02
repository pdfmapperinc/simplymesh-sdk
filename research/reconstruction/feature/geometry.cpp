// Isolated CGAL adapter. All geometry is in the caller's common reference frame.
#include <CGAL/Exact_predicates_inexact_constructions_kernel.h>
#include <CGAL/Polygon_mesh_processing/detect_features.h>
#include <CGAL/Polygon_mesh_processing/region_growing.h>
#include <CGAL/Surface_mesh.h>
#include <CGAL/Polygon_2.h>
#include <CGAL/Constrained_Delaunay_triangulation_2.h>
#include <CGAL/Triangulation_vertex_base_with_info_2.h>
#include <CGAL/squared_distance_3.h>
#include <iomanip>
#include <iostream>

using K = CGAL::Exact_predicates_inexact_constructions_kernel;
using Mesh = CGAL::Surface_mesh<K::Point_3>;
namespace PMP = CGAL::Polygon_mesh_processing;

K::Point_3 point() {
    double x,y,z;
    std::cin >> x >> y >> z;
    if (!std::isfinite(x) || !std::isfinite(y) || !std::isfinite(z))
        throw std::runtime_error("nonfinite input point");
    return {x,y,z};
}

int main(int argc, char** argv) {
    try {
        std::cin.exceptions(std::ios::badbit | std::ios::failbit);
        std::cout << std::setprecision(17);
        if (argc != 2) throw std::runtime_error("segment or distance required");
        if (std::string(argv[1]) == "distance") {
            size_t count;
            std::cin >> count;
            for (size_t i=0;i<count;++i) {
                std::array<K::Point_3,6> v;
                for (auto& p:v) p=point();
                K::Triangle_3 a(v[0],v[1],v[2]), b(v[3],v[4],v[5]);
                if (a.is_degenerate() || b.is_degenerate()) throw std::runtime_error("degenerate clearance input");
                std::cout << std::sqrt(CGAL::to_double(CGAL::squared_distance(a,b))) << '\n';
            }
        } else if (std::string(argv[1]) == "cdt") {
            using Vertex = CGAL::Triangulation_vertex_base_with_info_2<size_t,K>;
            using Tds = CGAL::Triangulation_data_structure_2<Vertex,CGAL::Constrained_triangulation_face_base_2<K>>;
            using CDT = CGAL::Constrained_Delaunay_triangulation_2<K,Tds>;
            size_t nb,total;
            std::cin >> nb >> total;
            if(nb<3 || total<nb || total>10000) throw std::runtime_error("invalid polygon size");
            CGAL::Polygon_2<K> polygon;
            CDT cdt;
            std::vector<CDT::Vertex_handle> rim;
            for (size_t i=0;i<total;++i) {
                double x,y; std::cin >> x >> y;
                K::Point_2 p(x,y);
                if (i<nb) polygon.push_back(p);
                if (i==nb && !polygon.is_simple()) throw std::runtime_error("self-crossing side rim");
                if (i>=nb && polygon.bounded_side(p)!=CGAL::ON_BOUNDED_SIDE) continue;
                auto count=cdt.number_of_vertices();
                auto v=cdt.insert(p);
                if(cdt.number_of_vertices()==count) throw std::runtime_error("duplicate planar vertex");
                v->info()=i;
                if(i<nb) rim.push_back(v);
            }
            if (!polygon.is_simple() || polygon.orientation()==CGAL::COLLINEAR)
                throw std::runtime_error("invalid side rim");
            for(size_t i=0;i<nb;++i) cdt.insert_constraint(rim[i],rim[(i+1)%nb]);
            for(auto f=cdt.finite_faces_begin();f!=cdt.finite_faces_end();++f) {
                auto a=f->vertex(0), b=f->vertex(1), c=f->vertex(2);
                if (polygon.bounded_side(CGAL::centroid(a->point(),b->point(),c->point()))!=CGAL::ON_BOUNDED_SIDE) continue;
                if(polygon.is_clockwise_oriented()) std::swap(b,c);
                std::cout<<a->info()<<' '<<b->info()<<' '<<c->info()<<'\n';
            }
        } else if (std::string(argv[1]) == "segment") {
            size_t nv,nf; double sharp_angle,band;
            std::cin >> nv >> nf >> sharp_angle >> band;
            Mesh m;
            for (size_t i=0;i<nv;++i) m.add_vertex(point());
            for (size_t i=0;i<nf;++i) {
                unsigned a,b,c; std::cin>>a>>b>>c;
                if (a>=nv || b>=nv || c>=nv || m.add_face(Mesh::Vertex_index(a),Mesh::Vertex_index(b),Mesh::Vertex_index(c))==Mesh::null_face())
                    throw std::runtime_error("invalid oriented support mesh");
            }
            auto edge=m.add_property_map<Mesh::Edge_index,bool>("e:sharp",false).first;
            auto patch=m.add_property_map<Mesh::Face_index,size_t>("f:patch",0).first;
            auto plane=m.add_property_map<Mesh::Face_index,size_t>("f:plane",0).first;
            PMP::sharp_edges_segmentation(m,sharp_angle,edge,patch);
            PMP::region_growing_of_planes_on_faces(m,plane,CGAL::parameters::maximum_distance(band).maximum_angle(8.).minimum_region_size(3));
            for (auto f:m.faces())
                std::cout << patch[f] << ' ' << (plane[f]==size_t(-1)?-1LL:static_cast<long long>(plane[f])) << '\n';
        } else throw std::runtime_error("unknown command");
    } catch(const std::exception& e) { std::cerr<<e.what()<<'\n'; return 1; }
}
