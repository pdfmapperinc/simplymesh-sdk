#include "material.hpp"
#include <png.h>
#include <webp/decode.h>
namespace material {
static Image decode(const std::vector<std::byte> &bytes, const std::string &mime) {
    need(bytes.size() < 16 * 1024 * 1024, "image_payload_limit");
    Image im;
    auto alloc = [&]() {
        need(im.w > 0 && im.h > 0 && im.w <= 2048 && im.h <= 2048, "image_dimension_limit");
        im.bytes.resize(4ull * im.w * im.h);
    };
    if (mime == "image/png") {
        png_image p{};
        p.version = PNG_IMAGE_VERSION;
        need(png_image_begin_read_from_memory(&p, bytes.data(), bytes.size()), "png_header");
        im.w = int(p.width);
        im.h = int(p.height);
        try {
            alloc();
            p.format = PNG_FORMAT_RGBA;
            need(png_image_finish_read(&p, nullptr, im.bytes.data(), 0, nullptr), "png_decode");
        } catch (...) {
            png_image_free(&p);
            throw;
        }
        png_image_free(&p);
    } else if (mime == "image/webp") {
        auto data = reinterpret_cast<const uint8_t *>(bytes.data());
        need(WebPGetInfo(data, bytes.size(), &im.w, &im.h), "webp_header");
        alloc();
        need(WebPDecodeRGBAInto(data, bytes.size(), im.bytes.data(), im.bytes.size(), 4 * im.w),
             "webp_decode");
    } else
        throw InputError("unsupported_image");
    return im;
}
std::vector<std::byte> png(const Image &im) {
    png_image p{};
    p.version = PNG_IMAGE_VERSION;
    p.format = PNG_FORMAT_RGBA;
    p.width = im.w;
    p.height = im.h;
    size_t n = 0;
    need(png_image_write_to_memory(&p, nullptr, &n, 0, im.bytes.data(), 0, nullptr), "png_size");
    std::vector<std::byte> out(n);
    need(png_image_write_to_memory(&p, out.data(), &n, 0, im.bytes.data(), 0, nullptr), "png_encode");
    out.resize(n);
    return out;
}
Paint paint(const GlbAsset &asset, int id, bool linear_pbr) {
    need(id >= 0, "implicit_material_unsupported");
    const auto &d = asset.document;
    const auto &mat = d.at("materials").at(id);
    auto mode = mat.value("alphaMode", std::string("OPAQUE"));
    need(mode == "OPAQUE" || mode == "MASK", "unsupported_alpha");
    need(!mat.contains("extensions") && !mat.contains("normalTexture") &&
             (linear_pbr || !mat.contains("occlusionTexture")) && !mat.contains("emissiveTexture"),
         "unsupported_material_channel");
    const auto pbr = mat.value("pbrMetallicRoughness", J::object());
    need(linear_pbr || !pbr.contains("metallicRoughnessTexture"), "unsupported_pbr_texture");
    Paint out;
    if (pbr.contains("baseColorFactor"))
        for (int i = 0; i < 4; ++i)
            out.factor[i] = pbr.at("baseColorFactor").at(i);
    if (!pbr.contains("baseColorTexture")) {
        out.image = {1, 1, {255, 255, 255, 255}};
        out.set = -1;
        return out;
    }
    auto texture = texture_binding(asset, pbr.at("baseColorTexture"), false);
    texture.factor = out.factor;
    return texture;
}
Paint texture_binding(const GlbAsset &asset, const J &bind, bool linear_data) {
    const auto &d = asset.document;
    Paint out;
    out.linear_data = linear_data;
    out.set = bind.value("texCoord", 0);
    if (bind.contains("extensions")) {
        const auto &ext = bind.at("extensions");
        need(ext.size() == 1 && ext.contains("KHR_texture_transform"), "unsupported_texture_transform");
        auto tr = ext.at("KHR_texture_transform");
        out.set = tr.value("texCoord", out.set);
        out.rotation = tr.value("rotation", 0.);
        if (tr.contains("scale"))
            out.scale = UV(tr["scale"][0].get<double>(), tr["scale"][1].get<double>());
        if (tr.contains("offset"))
            out.offset = UV(tr["offset"][0].get<double>(), tr["offset"][1].get<double>());
    }
    auto texture = d.at("textures").at(bind.at("index").get<int>());
    int source = texture.value("source", -1);
    if (texture.contains("extensions")) {
        const auto &ext = texture.at("extensions");
        need(ext.size() == 1 && ext.contains("EXT_texture_webp"), "unsupported_texture_extension");
        source = ext.at("EXT_texture_webp").at("source");
    }
    out.image = decode(asset.images.at(source), d.at("images").at(source).at("mimeType"));
    if (texture.contains("sampler")) {
        auto sampler = d.at("samplers").at(texture["sampler"].get<int>());
        need(!sampler.contains("extensions"), "unsupported_sampler_extension");
        const int mag = sampler.value("magFilter", 9729), min = sampler.value("minFilter", 9729);
        need((mag == 9728 || mag == 9729) && min == mag, "unsupported_mip_or_mixed_filter");
        out.nearest = mag == 9728;
        out.wrapS = sampler.value("wrapS", 10497);
        out.wrapT = sampler.value("wrapT", 10497);
    }
    return out;
}
static int wrap(int x, int n, int mode) {
    if (mode == 33071)
        return std::clamp(x, 0, n - 1);
    need(mode == 10497 || mode == 33648, "unsupported_wrap");
    int size = mode == 10497 ? n : 2 * n;
    int t = (x % size + size) % size;
    return t < n ? t : 2 * n - t - 1;
}
UV image_uv(const Paint &p, UV uv) {
    double c = std::cos(p.rotation), s = std::sin(p.rotation);
    UV a = uv.cwiseProduct(p.scale);
    // T increases downwards. The extension's positive angle points right towards up.
    return p.offset + UV(c * a.x() + s * a.y(), -s * a.x() + c * a.y());
}
RGBA sample(const Paint &p, UV uv) {
    UV t = image_uv(p, uv);
    need(t.allFinite() && t.cwiseAbs().maxCoeff() < 1.e5, "unsupported_uv_extent");
    const auto &im = p.image;
    auto pixel = [&](int x, int y) {
        int i = 4 * (wrap(x, im.w, p.wrapS) + im.w * wrap(y, im.h, p.wrapT));
        RGBA out;
        for (int j = 0; j < 4; ++j) {
            double v = im.bytes[i + j] / 255.;
            out[j] = (j == 3 || p.linear_data) ? v : to_linear(v);
        }
        return out;
    };
    double x = t.x() * im.w, y = t.y() * im.h;
    if (p.nearest)
        return pixel(int(std::floor(x)), int(std::floor(y)));
    x -= .5;
    y -= .5;
    int u = int(std::floor(x)), v = int(std::floor(y));
    double i = x - u, j = y - v;
    return (1 - i) * (1 - j) * pixel(u, v) + i * (1 - j) * pixel(u + 1, v) + (1 - i) * j * pixel(u, v + 1) +
           i * j * pixel(u + 1, v + 1);
}
RGBA shade(const GlbAsset &asset, const Face &f, const V &bary, const Paint &p, UV *corner_uv) {
    weights_ok(bary);
    const auto &pr = asset.scene.meshes[f.mesh].primitives[f.prim];
    auto *tex = pr.attribute("TEXCOORD_" + std::to_string(p.set));
    auto *color = pr.attribute("COLOR_0");
    need(tex || p.set == -1, "missing_source_uv");
    UV uv = UV::Zero();
    RGBA tint = RGBA::Zero();
    for (int j = 0; j < 3; ++j) {
        auto w = f.wedge[j];
        if (tex) {
            const auto &v = tex->values.at(w);
            uv += bary[j] * UV(v[0], v[1]);
        }
        RGBA k = RGBA::Ones();
        if (color)
            for (unsigned i = 0; i < color->width; ++i)
                k[i] = color->values.at(w)[i];
        tint += bary[j] * k;
    }
    if (corner_uv)
        *corner_uv = uv;
    if (p.linear_data)
        return sample(p, uv);
    return sample(p, uv).cwiseProduct(tint).cwiseProduct(p.factor);
}
} // namespace material
