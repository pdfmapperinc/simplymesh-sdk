#include "assetopt/glb.hpp"
#include "assetopt/topology.hpp"

#define CGLTF_IMPLEMENTATION
#include <cgltf.h>

#include <algorithm>
#include <bit>
#include <cmath>
#include <cstring>
#include <fstream>
#include <memory>
#include <span>
#include <unordered_set>

namespace assetopt {
namespace {

using Json = nlohmann::json;
using Bytes = std::vector<std::byte>;
using BytesView = std::span<const std::byte>;
constexpr std::string_view quantization = "KHR_mesh_quantization";
constexpr std::string_view texture_transform = "KHR_texture_transform";
constexpr std::string_view texture_webp = "EXT_texture_webp";
constexpr std::uint32_t glb_magic = 0x46546c67;
constexpr std::uint32_t json_chunk = 0x4e4f534a;
constexpr std::uint32_t bin_chunk = 0x004e4942;
constexpr std::size_t input_limit = 512 * 1024 * 1024;
constexpr std::size_t element_limit = 12'000'000;

std::uint32_t read_u32(BytesView bytes, std::size_t offset) {
    std::uint32_t result = 0;
    for (unsigned i = 0; i < 4; ++i) result |= std::to_integer<std::uint32_t>(bytes[offset + i]) << (i * 8);
    return result;
}

void append_u32(Bytes& bytes, std::uint32_t value) {
    for (unsigned i = 0; i < 4; ++i) bytes.push_back(std::byte((value >> (i * 8)) & 0xff));
}

void append_float(Bytes& bytes, float value) {
    append_u32(bytes, std::bit_cast<std::uint32_t>(value));
}

void pad(Bytes& bytes) {
    while (bytes.size() % 4) bytes.push_back(std::byte{0});
}

Bytes load_file(const std::filesystem::path& path) {
    std::ifstream file(path, std::ios::binary | std::ios::ate);
    if (!file) throw InputError("cannot open input GLB");
    const auto length = file.tellg();
    if (length < 28 || length > static_cast<std::streamoff>(input_limit)) {
        throw InputError("input outside supported GLB size range (28 bytes to 512 MiB)");
    }
    Bytes bytes(static_cast<std::size_t>(length));
    file.seekg(0);
    if (!file.read(reinterpret_cast<char*>(bytes.data()), length)) throw InputError("cannot read input GLB");
    return bytes;
}

std::size_t nonnegative(const Json& value) {
    if (value.is_number_unsigned()) return value.get<std::size_t>();
    if (value.is_number_integer() && value.get<std::int64_t>() >= 0) return value.get<std::size_t>();
    throw InputError("expected a nonnegative GLB integer");
}

std::size_t nonnegative_field(const Json& object, std::string_view field) {
    const auto value = object.find(field);
    return value == object.end() ? 0 : nonnegative(*value);
}

void check_binary_layout(const Json& document, std::size_t declared) {
    const auto& views = document.at("bufferViews");
    const auto& accessors = document.at("accessors");
    if (!views.is_array() || !accessors.is_array()) throw InputError("invalid GLB binary layout");
    for (const auto& view : views) {
        const auto offset = nonnegative_field(view, "byteOffset");
        const auto size = nonnegative(view.at("byteLength"));
        const auto stride = nonnegative_field(view, "byteStride");
        if (view.at("buffer") != 0 || !size || offset > declared || size > declared - offset ||
            (view.contains("byteStride") && (stride < 4 || stride > 252 || stride % 4)) ||
            view.contains("extensions")) {
            throw InputError("invalid or unsupported GLB buffer view");
        }
    }
    std::size_t total_elements = 0;
    for (const auto& accessor : accessors) {
        const auto count = nonnegative(accessor.at("count"));
        if (accessor.contains("sparse") || !accessor.contains("bufferView") ||
            count == 0 || count > element_limit - total_elements) {
            throw InputError("sparse, absent, oversized or empty accessor data is unsupported");
        }
        total_elements += count;
        const auto component = nonnegative(accessor.at("componentType"));
        std::size_t component_bytes = 0;
        switch (component) {
            case 5120: case 5121: component_bytes = 1; break;
            case 5122: case 5123: component_bytes = 2; break;
            case 5125: case 5126: component_bytes = 4; break;
            default: throw InputError("invalid GLB accessor component type");
        }
        const auto& type = accessor.at("type");
        std::size_t dimension = 0;
        if (type == "SCALAR") dimension = 1;
        if (type == "VEC2") dimension = 2;
        if (type == "VEC3") dimension = 3;
        if (type == "VEC4") dimension = 4;
        if (!dimension) throw InputError("unsupported GLB accessor type");
        const auto& view = views.at(nonnegative(accessor.at("bufferView")));
        const auto offset = nonnegative_field(accessor, "byteOffset");
        const auto size = nonnegative(view.at("byteLength"));
        const auto element = component_bytes * dimension;
        const auto stride = view.contains("byteStride") ? nonnegative(view.at("byteStride")) : element;
        if (offset > size || element > size - offset || stride < element ||
            (offset + nonnegative_field(view, "byteOffset")) % component_bytes != 0 ||
            offset % component_bytes != 0 || count - 1 > (size - offset - element) / stride) {
            throw InputError("GLB accessor data is misaligned or extends beyond its buffer view");
        }
    }
}

Json read_document(BytesView bytes, bool scalar_specular) {
    if (read_u32(bytes, 0) != glb_magic || read_u32(bytes, 4) != 2 || read_u32(bytes, 8) != bytes.size()) {
        throw InputError("invalid GLB 2 header or file length");
    }
    const std::size_t length = read_u32(bytes, 12);
    if (!length || length % 4 || length > bytes.size() - 28 || read_u32(bytes, 16) != json_chunk) {
        throw InputError("invalid GLB JSON chunk");
    }
    const std::size_t next = 20 + length;
    const std::size_t bin_length = read_u32(bytes, next);
    if (bin_length % 4 || bin_length != bytes.size() - next - 8 || read_u32(bytes, next + 4) != bin_chunk) {
        throw InputError("invalid GLB BIN chunk");
    }
    const auto* start = reinterpret_cast<const char*>(bytes.data() + 20);
    std::vector<std::unordered_set<std::string>> object_keys;
    const auto callback = [&](int depth, Json::parse_event_t event, Json& parsed) {
        if (depth > 128) throw InputError("GLB JSON nesting exceeds prototype limit");
        if (event == Json::parse_event_t::object_start) object_keys.emplace_back();
        if (event == Json::parse_event_t::object_end) object_keys.pop_back();
        if (event == Json::parse_event_t::key && !object_keys.back().insert(parsed.get<std::string>()).second) {
            throw InputError("duplicate GLB JSON object key");
        }
        return true;
    };
    auto document = Json::parse(start, start + length, callback);
    if (!document.is_object() || document.at("asset").at("version") != "2.0" ||
        document.contains("animations") || document.contains("skins")) {
        throw InputError("expected static glTF 2.0 content");
    }
    const auto used = document.value("extensionsUsed", Json::array());
    const auto required = document.value("extensionsRequired", Json::array());
    if (!used.is_array() || !required.is_array()) throw InputError("invalid GLB extension list");
    if (scalar_specular && std::ranges::find(used, Json("KHR_materials_specular")) == used.end()) {
        for (const auto& material : document.value("materials", Json::array()))
            if (material.value("extensions", Json::object()).contains("KHR_materials_specular"))
                throw InputError("undeclared specular material extension");
    }
    for (const auto& extension : used) {
        if (scalar_specular && extension == "KHR_materials_specular") {
            for (const auto& material : document.value("materials", Json::array())) {
                const auto exts = material.value("extensions", Json::object());
                if (!exts.contains("KHR_materials_specular")) continue;
                const auto& spec = exts.at("KHR_materials_specular");
                if (!spec.is_object()) throw InputError("invalid specular extension");
                for (const auto& [key, value] : spec.items()) {
                    if (key != "specularFactor" || !value.is_number() ||
                        !(value.get<double>() >= 0 && value.get<double>() <= 1))
                        throw InputError("only scalar specularFactor in [0,1] is supported");
                }
            }
            continue;
        }
        if (extension != quantization && extension != texture_transform && extension != texture_webp) {
            throw InputError("unsupported GLB extension: " + extension.dump());
        }
    }
    for (const auto& extension : required) {
        if (std::ranges::find(used, extension) == used.end()) throw InputError("undeclared required GLB extension");
    }
    if (std::find(used.begin(), used.end(), Json(quantization)) != used.end() &&
        std::find(required.begin(), required.end(), Json(quantization)) == required.end()) {
        throw InputError("KHR_mesh_quantization must be declared as required");
    }
    const auto& buffers = document.at("buffers");
    if (!buffers.is_array() || buffers.size() != 1 || buffers[0].contains("uri")) {
        throw InputError("expected exactly one embedded GLB buffer");
    }
    const auto declared = nonnegative(buffers[0].at("byteLength"));
    if (declared > bin_length || bin_length - declared > 3) throw InputError("invalid GLB buffer length");
    check_binary_layout(document, declared);
    return document;
}

bool is_float(const cgltf_accessor& a) {
    return a.component_type == cgltf_component_type_r_32f && !a.normalized;
}

bool is_normalized_unsigned(const cgltf_accessor& a) {
    return a.normalized && (a.component_type == cgltf_component_type_r_8u ||
                            a.component_type == cgltf_component_type_r_16u);
}

bool packed_integer(const cgltf_accessor& a) {
    return a.component_type == cgltf_component_type_r_8 || a.component_type == cgltf_component_type_r_8u ||
           a.component_type == cgltf_component_type_r_16 || a.component_type == cgltf_component_type_r_16u;
}

bool packed_direction(const cgltf_accessor& a) {
    return a.normalized &&
        (a.component_type == cgltf_component_type_r_8 || a.component_type == cgltf_component_type_r_16);
}

unsigned supported_width(const cgltf_attribute& a, bool quantized) {
    const auto& accessor = *a.data;
    const auto width = cgltf_num_components(accessor.type);
    switch (a.type) {
        case cgltf_attribute_type_normal:
            if (width == 3 && (is_float(accessor) || (quantized && packed_direction(accessor))) && std::string_view(a.name) == "NORMAL") return 3;
            break;
        case cgltf_attribute_type_tangent:
            if (width == 4 && (is_float(accessor) || (quantized && packed_direction(accessor))) && std::string_view(a.name) == "TANGENT") return 4;
            break;
        case cgltf_attribute_type_texcoord:
        case cgltf_attribute_type_color: {
            const bool uv = a.type == cgltf_attribute_type_texcoord;
            const auto expected = std::string(uv ? "TEXCOORD_" : "COLOR_") + std::to_string(a.index);
            if ((uv ? width == 2 : (width == 3 || width == 4)) &&
                a.index >= 0 && a.index <= 7 && a.name == expected &&
                (is_float(accessor) || is_normalized_unsigned(accessor) ||
                 (uv && quantized && packed_integer(accessor)))) return static_cast<unsigned>(width);
            break;
        }
        default:
            break;
    }
    throw InputError(std::string("unsupported attribute layout: ") + a.name);
}

void check_material_uv(const cgltf_material& material, Primitive& primitive) {
    const auto& pbr = material.pbr_metallic_roughness;
    const cgltf_texture_view* views[] = {
        &pbr.base_color_texture, &pbr.metallic_roughness_texture,
        &material.normal_texture, &material.occlusion_texture, &material.emissive_texture,
    };
    for (const auto* view : views) {
        if (!view->texture) continue;
        const auto& transform = view->transform;
        const auto texcoord = view->has_transform && transform.has_texcoord ? transform.texcoord : view->texcoord;
        const auto stream = std::ranges::find(primitive.attributes,
            "TEXCOORD_" + std::to_string(texcoord), &AttributeStream::semantic);
        if ((!view->texture->image && !view->texture->webp_image) || stream == primitive.attributes.end()) {
            throw InputError("material texture has no usable image or UV stream");
        }
        if (view->has_transform) {
            if (!std::isfinite(transform.scale[0]) || !std::isfinite(transform.scale[1]) ||
                !std::isfinite(transform.offset[0]) || !std::isfinite(transform.offset[1]) ||
                !std::isfinite(transform.rotation)) throw InputError("non-finite texture transform");
            // Rotation preserves the Euclidean norm. The largest axis scale
            // bounds the post-transform error of any delta in this stream.
            const double scale = std::max(std::abs(transform.scale[0]), std::abs(transform.scale[1]));
            stream->uv_error_scale = std::max(stream->uv_error_scale, scale);
        }
    }
}

Primitive read_primitive(const cgltf_data& data, const cgltf_primitive& from, bool quantized, TopologyView view) {
    if (from.type != cgltf_primitive_type_triangles || from.targets_count || from.has_draco_mesh_compression ||
        from.extensions_count || from.mappings_count) {
        throw InputError("expected an uncompressed, static triangle primitive");
    }
    const auto* positions = cgltf_find_accessor(&from, cgltf_attribute_type_position, 0);
    if (!positions || positions->type != cgltf_type_vec3 ||
        (!is_float(*positions) && (!quantized || !packed_integer(*positions)))) {
        throw InputError("expected a supported POSITION vec3 stream");
    }
    const auto count = positions->count;
    Primitive result;
    result.wedge_count = count;
    if (from.material) result.material = static_cast<int>(from.material - data.materials);
    std::vector<float> values(count * 3);
    if (cgltf_accessor_unpack_floats(positions, values.data(), values.size()) != values.size()) {
        throw InputError("could not decode POSITION");
    }
    result.positions.reserve(count);
    for (std::size_t i = 0; i < count; ++i) {
        const Vec3 p{values[3 * i], values[3 * i + 1], values[3 * i + 2]};
        if (!std::ranges::all_of(p, [](float x) { return std::isfinite(x); })) {
            throw InputError("non-finite POSITION");
        }
        result.positions.push_back(p);
    }
    for (std::size_t i = 0; i < from.attributes_count; ++i) {
        const auto& a = from.attributes[i];
        if (a.data == positions && std::string_view(a.name) == "POSITION") continue;
        if (a.data->count != count) throw InputError("attribute count differs from POSITION");
        const auto width = supported_width(a, quantized);
        values.resize(count * width);
        if (cgltf_accessor_unpack_floats(a.data, values.data(), values.size()) != values.size()) {
            throw InputError("could not decode vertex attribute");
        }
        auto& stream = result.attributes.emplace_back(AttributeStream{a.name, width, {}});
        stream.values.resize(count);
        for (std::size_t j = 0; j < count; ++j) {
            auto& destination = stream.values[j];
            std::copy_n(values.data() + j * width, width, destination.begin());
            if (packed_direction(*a.data) && (stream.semantic == "NORMAL" || stream.semantic == "TANGENT")) {
                const float length = std::hypot(destination[0], destination[1], destination[2]);
                if (length == 0.0f || std::abs(length - 1.0f) > 0.02f) {
                    throw InputError("invalid quantized normal or tangent");
                }
                for (unsigned k = 0; k < 3; ++k) destination[k] /= length;
            }
        }
    }
    std::ranges::sort(result.attributes, {}, &AttributeStream::semantic);
    if (std::ranges::adjacent_find(result.attributes, {}, &AttributeStream::semantic) != result.attributes.end()) {
        throw InputError("duplicate vertex attribute");
    }
    if (from.material) check_material_uv(*from.material, result);

    const auto* indices = from.indices;
    if (indices && (indices->type != cgltf_type_scalar || indices->normalized ||
        (indices->component_type != cgltf_component_type_r_8u &&
         indices->component_type != cgltf_component_type_r_16u &&
         indices->component_type != cgltf_component_type_r_32u))) {
        throw InputError("invalid triangle indices accessor");
    }
    const auto index_count = indices ? indices->count : count;
    if (index_count % 3 || !index_count) throw InputError("invalid triangle index count");
    result.corners.reserve(index_count);
    for (std::size_t i = 0; i < index_count; ++i) {
        const auto index = indices ? cgltf_accessor_read_index(indices, i) : i;
        if (index >= count) throw InputError("triangle index out of range");
        result.corners.push_back({static_cast<Index>(index), static_cast<Index>(index)});
    }
    if (view == TopologyView::canonical) infer_exact_seams(result);
    return result;
}

bool image_signature(BytesView bytes, std::string_view mime) {
    if (mime == "image/webp") {
        if (bytes.size() < 20 || bytes.size() % 2 ||
            std::memcmp(bytes.data(), "RIFF", 4) != 0 || std::memcmp(bytes.data() + 8, "WEBP", 4) != 0 ||
            std::size_t(read_u32(bytes, 4)) + 8 != bytes.size()) return false;
        bool bitstream = false;
        for (std::size_t offset = 12; offset < bytes.size();) {
            if (bytes.size() - offset < 8) return false;
            const auto chunk_size = read_u32(bytes, offset + 4);
            if (chunk_size > bytes.size() - offset - 8) return false;
            bitstream |= std::memcmp(bytes.data() + offset, "VP8 ", 4) == 0 ||
                         std::memcmp(bytes.data() + offset, "VP8L", 4) == 0;
            offset += 8 + std::size_t(chunk_size) + (chunk_size % 2);
            if (offset > bytes.size()) return false;
        }
        return bitstream;
    }
    if (mime == "image/jpeg") {
        return bytes.size() >= 4 && bytes[0] == std::byte{0xff} && bytes[1] == std::byte{0xd8} &&
            bytes[bytes.size() - 2] == std::byte{0xff} && bytes.back() == std::byte{0xd9};
    }
    constexpr std::byte png[] = {
        std::byte{0x89}, std::byte{0x50}, std::byte{0x4e}, std::byte{0x47},
        std::byte{0x0d}, std::byte{0x0a}, std::byte{0x1a}, std::byte{0x0a},
    };
    return mime == "image/png" && bytes.size() >= 33 &&
        std::ranges::equal(png, bytes.first(sizeof(png)));
}

void remove_geometry_extensions(Json& document) {
    for (const auto* key : {"extensionsUsed", "extensionsRequired"}) {
        if (!document.contains(key)) continue;
        auto& extensions = document.at(key);
        const auto found = std::find(extensions.begin(), extensions.end(), Json(quantization));
        if (found != extensions.end()) extensions.erase(found);
        if (extensions.empty()) document.erase(key);
    }
}

Json payload_document(Json document) {
    remove_geometry_extensions(document);
    document.erase("buffers");
    document.erase("bufferViews");
    document.erase("accessors");
    if (document.contains("images")) {
        for (auto& image : document["images"]) image.erase("bufferView");
    }
    for (auto& mesh : document.at("meshes")) {
        for (auto& primitive : mesh.at("primitives")) {
            primitive.erase("indices");
            primitive.erase("attributes");
            primitive.erase("mode");
        }
    }
    return document;
}

std::size_t add_view(Json& document, std::size_t offset, std::size_t length, int target = 0) {
    auto& views = document["bufferViews"];
    Json view = {{"buffer", 0}, {"byteOffset", offset}, {"byteLength", length}};
    if (target) view["target"] = target;
    views.push_back(std::move(view));
    return views.size() - 1;
}

std::size_t add_accessor(Json& document, Json accessor, std::size_t offset, std::size_t length, int target) {
    accessor["bufferView"] = add_view(document, offset, length, target);
    auto& accessors = document["accessors"];
    accessors.push_back(std::move(accessor));
    return accessors.size() - 1;
}

void encode_primitive(Json& document, Json& output, Bytes& bin, const Primitive& primitive, bool packed) {
    constexpr auto unused = std::numeric_limits<Index>::max();
    std::vector<Index> remap(primitive.wedge_count, unused);
    std::vector<Corner> vertices;
    std::vector<Index> indices;
    indices.reserve(primitive.corners.size());
    for (const auto c : primitive.corners) {
        if (remap[c.wedge] == unused) {
            remap[c.wedge] = static_cast<Index>(vertices.size());
            vertices.push_back(c);
        }
        indices.push_back(remap[c.wedge]);
    }
    const std::size_t index_offset = bin.size();
    const bool small = vertices.size() <= 65535;
    for (const auto index : indices) {
        if (small) {
            bin.push_back(std::byte(index & 0xff));
            bin.push_back(std::byte((index >> 8) & 0xff));
        } else {
            append_u32(bin, index);
        }
    }
    output["indices"] = add_accessor(document, {{"componentType", small ? 5123 : 5125},
        {"count", indices.size()}, {"type", "SCALAR"}}, index_offset, bin.size() - index_offset, 34963);
    pad(bin);
    Bounds bounds;
    const std::size_t position_offset = bin.size();
    for (const auto c : vertices) {
        const auto& position = primitive.positions[c.vertex];
        bounds.add({position[0], position[1], position[2]});
        for (const auto x : position) {
            if (packed) {
                const auto value = static_cast<std::uint16_t>(x);
                bin.push_back(std::byte(value & 255));
                bin.push_back(std::byte(value >> 8));
            } else append_float(bin, x);
        }
        if (packed) { bin.push_back(std::byte{}); bin.push_back(std::byte{}); }

    }
    Json attributes = {{"POSITION", add_accessor(document, {{"componentType", packed ? 5123 : 5126}, {"count", vertices.size()},
        {"type", "VEC3"}, {"min", bounds.min}, {"max", bounds.max}}, position_offset,
        bin.size() - position_offset, 34962)}};
    if (packed) document["bufferViews"].back()["byteStride"] = 8;
    for (const auto& stream : primitive.attributes) {
        const std::size_t attribute_offset = bin.size();
        for (const auto c : vertices) {
            for (unsigned i = 0; i < stream.width; ++i) append_float(bin, stream.values[c.wedge][i]);
        }
        attributes[stream.semantic] = add_accessor(document, {{"componentType", 5126},
            {"count", vertices.size()}, {"type", "VEC" + std::to_string(stream.width)}},
            attribute_offset, bin.size() - attribute_offset, 34962);
    }
    output["attributes"] = std::move(attributes);
}

}

static GlbAsset read_profile(const std::filesystem::path& path, TopologyView view, bool scalar_specular) {
    const auto bytes = load_file(path);
    GlbAsset asset;
    try {
        asset.document = read_document(bytes, scalar_specular);
    } catch (const Json::exception& error) {
        throw InputError(std::string("invalid GLB metadata: ") + error.what());
    }

    const cgltf_options options{};
    cgltf_data* parsed = nullptr;
    const auto parse_status = cgltf_parse(&options, bytes.data(), bytes.size(), &parsed);
    std::unique_ptr<cgltf_data, decltype(&cgltf_free)> data(parsed, &cgltf_free);
    if (parse_status != cgltf_result_success ||
        cgltf_load_buffers(&options, data.get(), nullptr) != cgltf_result_success ||
        cgltf_validate(data.get()) != cgltf_result_success) {
        throw InputError("cgltf rejected the GLB document or binary accessors");
    }
    if (data->meshes_count == 0 || data->nodes_count > 100'000 || data->nodes_count == 0) {
        throw InputError("unsupported mesh or node count");
    }
    asset.scene.material_count = data->materials_count;
    asset.scene.texture_count = data->textures_count;
    const auto used = asset.document.value("extensionsUsed", Json::array());
    const auto required = asset.document.value("extensionsRequired", Json::array());
    const bool webp_declared = std::find(used.begin(), used.end(), Json(texture_webp)) != used.end();
    const bool webp_required = std::find(required.begin(), required.end(), Json(texture_webp)) != required.end();
    for (std::size_t i = 0; i < data->textures_count; ++i) {
        const auto& texture = data->textures[i];
        if (texture.has_webp && (!webp_declared || !texture.webp_image || !texture.webp_image->mime_type ||
            std::string_view(texture.webp_image->mime_type) != "image/webp" || (!texture.image && !webp_required))) {
            throw InputError("invalid EXT_texture_webp source or missing required extension");
        }
        if (texture.image && texture.image->mime_type &&
            std::string_view(texture.image->mime_type) == "image/webp") {
            throw InputError("core texture source cannot reference WebP");
        }
    }
    for (std::size_t i = 0; i < data->images_count; ++i) {
        const auto& image = data->images[i];
        if (!image.buffer_view || image.uri || !image.mime_type) throw InputError("expected an embedded PNG/JPEG/WebP image");
        const BytesView image_bytes{reinterpret_cast<const std::byte*>(cgltf_buffer_view_data(image.buffer_view)),
                                    image.buffer_view->size};
        if ((std::string_view(image.mime_type) == "image/webp" && !webp_declared) ||
            !image_signature(image_bytes, image.mime_type)) throw InputError("invalid or unsupported image signature");
        asset.scene.image_bytes += image_bytes.size();
        asset.images.emplace_back(image_bytes.begin(), image_bytes.end());
    }
    const bool quantized = std::find(used.begin(), used.end(), Json(quantization)) != used.end();
    for (std::size_t i = 0; i < data->meshes_count; ++i) {
        const auto& mesh = data->meshes[i];
        if (mesh.weights_count) throw InputError("morph weights are unsupported");
        auto& target = asset.scene.meshes.emplace_back();
        for (std::size_t j = 0; j < mesh.primitives_count; ++j) {
            target.primitives.push_back(read_primitive(*data, mesh.primitives[j], quantized, view));
        }
    }
    for (std::size_t i = 0; i < data->nodes_count; ++i) {
        const auto& node = data->nodes[i];
        if (!node.mesh) continue;
        unsigned depth = 0;
        for (const auto* parent = node.parent; parent; parent = parent->parent) {
            if (++depth > 256) throw InputError("node hierarchy exceeds the prototype depth limit");
        }
        Instance instance{i, static_cast<std::size_t>(node.mesh - data->meshes), {}, {}};
        cgltf_node_transform_local(&node, instance.local.data());
        cgltf_node_transform_world(&node, instance.world.data());
        asset.scene.instances.push_back(instance);
    }
    measure(asset.scene);
    return asset;
}

GlbAsset read_glb(const std::filesystem::path& path, TopologyView view) {
    return read_profile(path, view, false);
}

GlbAsset read_glb_scalar_specular(const std::filesystem::path& path) {
    return read_profile(path, TopologyView::canonical, true);
}

void write_glb(const GlbAsset& envelope, const SceneAsset& scene, const std::filesystem::path& path, PositionEncoding encoding) {
    measure(scene);
    Json document = envelope.document;
    remove_geometry_extensions(document);
    document["accessors"] = Json::array();
    document["bufferViews"] = Json::array();
    Bytes bin;
    for (std::size_t i = 0; i < scene.meshes.size(); ++i) {
        const auto& mesh = scene.meshes[i];
        for (std::size_t j = 0; j < mesh.primitives.size(); ++j) {
            auto& primitive = document.at("meshes").at(i).at("primitives").at(j);
            const auto& original = envelope.document.at("accessors").at(primitive.at("attributes").at("POSITION").get<std::size_t>());
            const bool packed = encoding == PositionEncoding::preserve_exact_u16 &&
                original.at("componentType") == 5123 && !original.value("normalized",false) &&
                std::ranges::all_of(mesh.primitives[j].positions, [](const Vec3& v) {
                    return std::ranges::all_of(v, [](float x){ return x >= 0 && x <= 65535 && std::trunc(x) == x; });
                });
            if (packed) for (auto key : {"extensionsUsed","extensionsRequired"}) {
                auto& list = document[key];
                if (std::find(list.begin(),list.end(),Json(quantization)) == list.end()) list.push_back(quantization);
            }
            encode_primitive(document, primitive, bin, mesh.primitives[j], packed);
        }
    }
    for (std::size_t i = 0; i < envelope.images.size(); ++i) {
        const auto& image = envelope.images[i];
        auto& output = document.at("images").at(i);
        output["bufferView"] = add_view(document, bin.size(), image.size());
        bin.insert(bin.end(), image.begin(), image.end());
        pad(bin);
    }
    document.at("buffers").at(0)["byteLength"] = bin.size();
    std::string json = document.dump();
    while (json.size() % 4) json.push_back(' ');
    const auto length = 28 + json.size() + bin.size();
    if (length > input_limit) throw std::runtime_error("encoded GLB exceeds the prototype file limit");
    Bytes header;
    append_u32(header, glb_magic);
    append_u32(header, 2);
    append_u32(header, static_cast<std::uint32_t>(length));
    append_u32(header, static_cast<std::uint32_t>(json.size()));
    append_u32(header, json_chunk);
    std::ofstream file(path, std::ios::binary | std::ios::trunc);
    file.write(reinterpret_cast<const char*>(header.data()), static_cast<std::streamsize>(header.size()));
    file.write(json.data(), static_cast<std::streamsize>(json.size()));
    header.clear();
    append_u32(header, static_cast<std::uint32_t>(bin.size()));
    append_u32(header, bin_chunk);
    file.write(reinterpret_cast<const char*>(header.data()), static_cast<std::streamsize>(header.size()));
    file.write(reinterpret_cast<const char*>(bin.data()), static_cast<std::streamsize>(bin.size()));
    file.close();
    if (!file) throw std::runtime_error("could not write GLB");
}

bool equivalent_payload(const GlbAsset& left, const GlbAsset& right) {
    return left.images == right.images && payload_document(left.document) == payload_document(right.document);
}

}
