#include "visual.hpp"
#include "content_identity.hpp"
#include "assetopt/application.hpp"
#include "assetopt/scene.hpp"

#include <cmath>
#include <fstream>
#include <thread>

namespace assetopt {
using Json = nlohmann::json;
namespace fs = std::filesystem;
using Clock = std::chrono::steady_clock;

VisualProvider::VisualProvider(fs::path channel, fs::path package, std::chrono::seconds timeout)
    : channel_(std::move(channel)), package_(std::move(package)), timeout_(timeout) {
    if (enabled() && (!fs::is_directory(channel_) || !fs::is_empty(channel_))) {
        throw InputError("visual channel must be a new empty job directory");
    }
}

namespace {
bool validate_rows(const Json& rows, bool holdout, double iou_limit) {
    const std::vector<std::string> names =
        holdout ? std::vector<std::string>{"diagonal", "lower-diagonal"}
                : std::vector<std::string>{"front", "rear", "left", "right", "above", "below"};
    if (!rows.is_array() || rows.size() != names.size()) throw std::runtime_error("missing visual views");
    bool passed = true;
    unsigned measurable = 0;
    for (unsigned i = 0; i < rows.size(); ++i) {
        const auto& row = rows.at(i);
        if (row.at("view") != names[i] || row.at("holdout") != holdout) throw std::runtime_error("unexpected camera");
        for (const auto* key :
             {"reference_pixels", "lost_pixels", "gained_pixels", "new_enclosed_background_pixels"}) {
            if (!row.at(key).is_number_unsigned() || row.at(key) > 256 * 256)
                throw std::runtime_error("invalid pixel count");
        }
        const int reference = row.at("reference_pixels"), lost = row.at("lost_pixels"),
                  gained = row.at("gained_pixels");
        if (lost > reference || reference + gained > 256 * 256) throw std::runtime_error("invalid silhouette counts");
        if (reference + gained == 0) {
            if (!row.at("iou").is_null() || !row.at("masked_rgb_mae_linear").is_null())
                throw std::runtime_error("invalid empty view");
            continue;
        }
        ++measurable;
        const double iou = row.at("iou").get<double>();
        const double expected = double(reference - lost) / (reference + gained);
        if (!std::isfinite(iou) || std::abs(iou - expected) > 1e-8)
            throw std::runtime_error("inconsistent silhouette IoU");
        if (reference == lost) {
            passed = false;
            continue;
        }
        const double mae = row.at("masked_rgb_mae_linear").get<double>();
        if (!std::isfinite(mae) || mae < 0 || mae > 1) throw std::runtime_error("invalid RGB MAE");
        if (iou < iou_limit || mae > 0.04 ||
            row.at("new_enclosed_background_pixels").get<unsigned>() > std::max(4.0, reference * 0.0005))
            passed = false;
    }
    return passed && measurable > 0;
}
} // namespace

Json VisualProvider::evaluate(unsigned lod, bool holdout, const fs::path& file,
                              const std::string& candidate_id, const std::string& digest, bool original_fallback,
                              const std::function<void()>& checkpoint) {
    const auto start = Clock::now();
    const auto id = ++sequence_;
    const auto token = std::to_string(id);
    const auto phase = holdout ? "final" : "selection";
    const auto evidence = fs::path("visual") / (token + "-" + phase);
    fs::create_directories(package_ / evidence);
    if (sha256_file(file) != digest) throw std::runtime_error("candidate changed before visual request");
    const Json request = {{"protocol", 2},
                          {"candidate_id", candidate_id},
                          {"sha256", digest},
                          {"id", id},
                          {"lod", lod},
                          {"phase", phase},
                          {"size", 256},
                          {"original", utf8(package_ / "source_original.glb")},
                          {"repaired", utf8(package_ / "source_repaired.glb")},
                          {"candidate", utf8(file)},
                          {"evidence", utf8(package_ / evidence)}};
    const auto pending = channel_ / ("request-" + token + ".tmp");
    {
        std::ofstream stream(pending, std::ios::binary);
        stream << request.dump();
        stream.close();
        if (!stream) throw std::runtime_error("could not write visual request");
    }
    fs::rename(pending, channel_ / ("request-" + token + ".json"));
    Json result = {{"id", id}, {"phase", phase}, {"evidence", utf8(evidence)}, {"status", "provider_error"},
                   {"candidate_id", candidate_id}, {"sha256", digest}};
    const auto response = channel_ / ("response-" + token + ".json");
    while (!fs::is_regular_file(response) && !fs::exists(channel_ / "stopped") && Clock::now() - start < timeout_) {
        checkpoint();
        std::this_thread::sleep_for(std::chrono::milliseconds(30));
    }
    checkpoint();
    if (fs::is_regular_file(response)) {
        try {
            if (fs::file_size(response) > 128 * 1024) throw std::runtime_error("oversize visual response");
            const auto data = Json::parse(std::ifstream(response, std::ios::binary));
            if (data.at("protocol") != 2 || data.at("candidate_id") != candidate_id || data.at("sha256") != digest || data.at("id") != id || data.at("phase") != phase ||
                data.at("lod") != lod || data.at("size") != 256)
                throw std::runtime_error("visual protocol mismatch");
            if (sha256_file(file) != digest) throw std::runtime_error("candidate changed during visual verification");
            bool passed = true;
            for (const auto* pair : {"original_repaired", "repaired_candidate", "original_candidate"}) {
                const auto limit =
                    std::string_view(pair) == "original_repaired" ? silhouette_limits[0] : silhouette_limits.at(lod);
                const bool pair_passed = validate_rows(data.at("comparisons").at(pair).at("views"), holdout, limit);
                if (!original_fallback || std::string_view(pair) == "original_candidate") passed &= pair_passed;
            }
            result["comparisons"] = data.at("comparisons");
            result["renderer"] = data.at("renderer");
            result["status"] = passed ? "passed" : "rejected";
            if (data.contains("renderer_peak_rss_bytes"))
                result["renderer_peak_rss_bytes"] = data.at("renderer_peak_rss_bytes");
        } catch (const std::exception& e) {
            result["reason"] = e.what();
        }
    } else {
        result["reason"] = fs::exists(channel_ / "unavailable") ? "renderer_unavailable"
                         : fs::exists(channel_ / "stopped") ? "renderer_exited_without_response" : "renderer_timeout";
    }
    result["duration_ms"] = std::chrono::duration<double, std::milli>(Clock::now() - start).count();
    wait_ms_ += result.at("duration_ms").get<double>();
    return result;
}
} // namespace assetopt
