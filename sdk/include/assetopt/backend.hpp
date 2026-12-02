#pragma once

#include "assetopt/scene.hpp"

#include <string_view>

namespace assetopt {

struct Simplification {
    Primitive primitive;
    float estimated_error{};
};

class SimplificationBackend {
public:
    virtual ~SimplificationBackend() = default;
    virtual std::string_view name() const = 0;
    virtual Simplification simplify(const Primitive& input, std::size_t target_triangles,
                                    float relative_error) const = 0;
};

const SimplificationBackend& cpu_backend();

}
