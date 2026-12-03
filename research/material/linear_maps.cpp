#include "linear_maps.hpp"
namespace material {
static bool compatible(const Paint &a, const Paint &b) {
    return a.set == b.set && a.scale == b.scale && a.offset == b.offset && a.rotation == b.rotation &&
           a.wrapS == b.wrapS && a.wrapT == b.wrapT && a.nearest == b.nearest && a.image.w == b.image.w &&
           a.image.h == b.image.h;
}

LinearMaps::LinearMaps(const GlbAsset &source, int material, int size, bool enabled) {
    if (!enabled)
        return;
    const auto &mat = source.document.at("materials").at(material);
    const auto pbr = mat.value("pbrMetallicRoughness", J::object());
    if (pbr.contains("metallicRoughnessTexture"))
        mr_ = texture_binding(source, pbr.at("metallicRoughnessTexture"), true);
    if (mat.contains("occlusionTexture"))
        ao_ = texture_binding(source, mat.at("occlusionTexture"), true);
    if (!mr_ && !ao_)
        return;
    if (mr_ && ao_ && !compatible(*mr_, *ao_))
        ao_image_ = 1;
    for (size_t i = 0; i <= ao_image_; ++i)
        images_.push_back({size, size, std::vector<unsigned char>(4ull * size * size)});
}

void LinearMaps::sample_at(size_t pixel, const GlbAsset &source, const Face &face, const V &weights) {
    if (images_.empty())
        return;
    for (auto &img : images_)
        img.bytes[pixel * 4 + 3] = 255;
    auto byte = [](double v) { return static_cast<unsigned char>(std::lround(255 * std::clamp(v, 0., 1.))); };
    if (mr_) {
        auto raw = shade(source, face, weights, *mr_);
        images_[0].bytes[pixel * 4 + 1] = byte(raw[1]);
        images_[0].bytes[pixel * 4 + 2] = byte(raw[2]);
    }
    if (ao_)
        images_[ao_image_].bytes[pixel * 4] = byte(shade(source, face, weights, *ao_)[0]);
}

void LinearMaps::copy_pixel(size_t dest, size_t source) {
    for (auto &img : images_)
        std::copy_n(img.bytes.begin() + 4 * source, 4, img.bytes.begin() + 4 * dest);
}
void LinearMaps::clear_pixel(size_t dest) {
    for (auto &img : images_)
        std::fill_n(img.bytes.begin() + 4 * dest, 4, 0);
}

void LinearMaps::append(GlbAsset &asset, int material, int sampler) const {
    if (images_.empty())
        return;
    auto &doc = asset.document;
    if (doc.at("samplers").at(sampler).at("magFilter") != 9729) {
        sampler = int(doc.at("samplers").size());
        doc.at("samplers")
            .push_back({{"wrapS", 33071}, {"wrapT", 33071}, {"minFilter", 9729}, {"magFilter", 9729}});
    }
    int first = int(doc.at("textures").size());
    for (const auto &image : images_) {
        int id = int(asset.images.size());
        asset.images.push_back(png(image));
        doc.at("images").push_back({{"mimeType", "image/png"}});
        doc.at("textures").push_back({{"source", id}, {"sampler", sampler}});
    }
    auto &mat = doc.at("materials").at(material);
    // Store raw linear channels. All scalar factors and occlusion strength remain in the material.
    if (mr_)
        mat["pbrMetallicRoughness"]["metallicRoughnessTexture"] = {{"index", first}, {"texCoord", 0}};
    if (ao_) {
        auto info = J{{"index", first + int(ao_image_)}, {"texCoord", 0}};
        if (mat.at("occlusionTexture").contains("strength"))
            info["strength"] = mat.at("occlusionTexture").at("strength");
        mat["occlusionTexture"] = info;
    }
}
} // namespace material
