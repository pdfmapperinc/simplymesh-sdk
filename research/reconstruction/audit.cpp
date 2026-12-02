// Independent research driver of the unmodified SDK 0.6.0 intersection gate.
#include "assetopt/glb.hpp"
#include "assetopt/protection.hpp"
#include "assetopt/intersections.hpp"
#include <fstream>
#include <iostream>
#include <numeric>

using namespace assetopt;
int main(int argc,char** argv) {
    try {
        if(argc!=6) throw InputError("original repaired mapping candidate prefix|generated");
        auto original=read_glb(argv[1]).scene, repaired=read_glb(argv[2]).scene, candidate=read_glb(argv[4]).scene;
        const auto& faces=candidate.meshes.at(0).primitives.at(0).corners;
        std::vector<Index> current(faces.size()/3,no_origin);
        std::vector<Index> source;
        std::ifstream file(argv[3]);
        const auto map=nlohmann::json::parse(file).at("primitives").at(0).at("repaired_face_to_source_face");
        for(const auto& f:map) source.push_back(f.is_null()?no_origin:f.get<Index>());
        if(std::string(argv[5])=="prefix"){
            auto unchanged=candidate;
            const auto count=repaired.meshes.at(0).primitives.at(0).corners.size();
            if(count>faces.size()) throw InputError("missing claimed prefix");
            unchanged.meshes.at(0).primitives.at(0).corners.resize(count);
            if(!equivalent_geometry(repaired,unchanged)) throw InputError("exact prefix not verified");
            std::iota(current.begin(),current.begin()+count/3,0u);
        } else if(std::string(argv[5])!="generated") throw InputError("unknown origin policy");
        FaceOrigins links{{current}},repair_links{{source}};
        auto base=intersections(original);
        auto ref=intersections(repaired,&original,&base,&repair_links);
        auto a=intersections(candidate,&repaired,&ref,&links);
        for(auto& f:links[0][0]) if(f!=no_origin) f=source.at(f);
        auto b=intersections(candidate,&original,&base,&links);
        nlohmann::json report={{"baseline_ok",base.complete && ref.complete && ref.passed},{"vs_repaired",a.report},
                                {"vs_original",b.report},{"repaired_vs_original",ref.report}};
        if (a.complete) {
            const auto& p=candidate.meshes[0].primitives[0];
            const auto map=protect_defects(p,analyze(p),a,0,0,current,false).report;
            for (const char* k:{"protected_faces","protected_vertices","fully_locked_faces","protected_area_fraction",
                                "eligible_edges_before_link_and_cost","upper_bound_removed_faces"})
                report["candidate_protection"][k]=map.at(k);
        }
        std::cout<<report.dump()<<'\n';
        return base.complete && ref.passed && a.passed && b.passed ? 0 : 4;
    } catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
