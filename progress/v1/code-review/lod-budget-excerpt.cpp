struct Level {
    double ratio;
    QualityLimits limits;
};

constexpr std::array levels{
    Level{0.40, {0.0005, 0.002}}, Level{0.25, {0.001, 0.005}},
    Level{0.12, {0.003, 0.012}}, Level{0.05, {0.008, 0.030}},
};

std::size_t target_for(std::size_t triangles, double ratio) {
    return std::max(std::size_t{1}, static_cast<std::size_t>(std::ceil(triangles * ratio)));
}
