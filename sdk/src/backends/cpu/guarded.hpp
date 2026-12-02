#pragma once
#include "assetopt/backend.hpp"

namespace assetopt {
// Restrict the proposal to single-wedge, position-only surfaces. Face indices
// and positions remain in the repaired reference frame throughout the replay.
Primitive replay_safe_collapses(const Primitive& reference, const Primitive& proposal,
                                std::span<const unsigned char> wedge_locks, double plane_distance, std::size_t target,
                                Simplification& result, const ReplayOptions* options);
} // namespace assetopt
