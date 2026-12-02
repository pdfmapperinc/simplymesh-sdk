MeshRepair repair_conservatively(const Primitive& source, const MeshAnalysis& diagnosed,
                                std::span<const VerifiedTriangleGap> verified_gaps) {
    MeshRepair result{source, std::vector<Index>(source.corners.size() / 3),
        std::vector<Index>(source.corners.size()), {}};
    std::iota(result.face_sources.begin(), result.face_sources.end(), Index{0});
    std::iota(result.corner_sources.begin(), result.corner_sources.end(), Index{0});
    auto analysis = diagnosed;
    remove_faces(result, analysis, analysis.equivalent_faces, "remove_equivalent_triangles");
    remove_faces(result, analysis, redundant_zero_area(result.reference, analysis), "remove_redundant_zero_area_triangles");
    orient(result, analysis);
    split_fans(result, analysis);
    for (const auto& gap : verified_gaps) {
        if (!fill_verified_gap(result, analysis, gap.vertices)) {
            result.actions.push_back({"fill_verified_triangle_gap", {}, 1, false,
                "gap_failed_size_adjacency_attribute_or_overlap_checks"});
        }
    }
    compact(result, analysis);
    if (!analysis.boundaries.empty()) {
        result.actions.push_back({"fill_holes_or_bridge_cracks", {}, analysis.boundaries.size(), false,
            "no_independent_evidence_of_accidental_opening"});
    }
    return result;
}
