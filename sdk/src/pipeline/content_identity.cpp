#include "content_identity.hpp"

#include <array>
#include <fstream>
#include <memory>
#include <stdexcept>

#if defined(__APPLE__)
#include <CommonCrypto/CommonDigest.h>
#elif defined(_WIN32)
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <bcrypt.h>
#else
#include <openssl/evp.h>
#endif

namespace assetopt {
namespace {
class Digest {
public:
    Digest() {
#if defined(__APPLE__)
        check(CC_SHA256_Init(&state_) == 1);
#elif defined(_WIN32)
        BCRYPT_ALG_HANDLE provider{};
        check(BCryptOpenAlgorithmProvider(&provider, BCRYPT_SHA256_ALGORITHM, nullptr, 0) == 0);
        const auto status = BCryptCreateHash(provider, &state_, nullptr, 0, nullptr, 0, 0);
        if (status != 0) BCryptCloseAlgorithmProvider(provider, 0);
        check(status == 0);
        provider_ = provider;
#else
        check(state_ && EVP_DigestInit_ex(state_.get(), EVP_sha256(), nullptr) == 1);
#endif
    }

    ~Digest() {
#if defined(_WIN32)
        BCryptDestroyHash(state_);
        BCryptCloseAlgorithmProvider(provider_, 0);
#endif
    }

    void append(unsigned char* bytes, unsigned count) {
#if defined(__APPLE__)
        check(CC_SHA256_Update(&state_, bytes, count) == 1);
#elif defined(_WIN32)
        check(BCryptHashData(state_, bytes, count, 0) == 0);
#else
        check(EVP_DigestUpdate(state_.get(), bytes, count) == 1);
#endif
    }

    std::array<unsigned char, 32> finish() {
        std::array<unsigned char, 32> bytes{};
#if defined(__APPLE__)
        check(CC_SHA256_Final(bytes.data(), &state_) == 1);
#elif defined(_WIN32)
        check(BCryptFinishHash(state_, bytes.data(), static_cast<ULONG>(bytes.size()), 0) == 0);
#else
        check(EVP_DigestFinal_ex(state_.get(), bytes.data(), nullptr) == 1);
#endif
        return bytes;
    }
private:
    static void check(bool ok) {
        if (!ok) throw std::runtime_error("SHA-256 provider failed");
    }
#if defined(__APPLE__)
    CC_SHA256_CTX state_{};
#elif defined(_WIN32)
    BCRYPT_ALG_HANDLE provider_{};
    BCRYPT_HASH_HANDLE state_{};
#else
    std::unique_ptr<EVP_MD_CTX, decltype(&EVP_MD_CTX_free)> state_{EVP_MD_CTX_new(), EVP_MD_CTX_free};
#endif
};
}

std::string sha256_file(const std::filesystem::path& path) {
    std::ifstream file(path, std::ios::binary);
    if (!file) throw std::runtime_error("could not read GLB for SHA-256");
    Digest digest;
    std::array<unsigned char, 64 * 1024> buffer;
    while (file) {
        file.read(reinterpret_cast<char*>(buffer.data()), buffer.size());
        if (const auto count = file.gcount(); count > 0) digest.append(buffer.data(), static_cast<unsigned>(count));
    }
    if (!file.eof() || file.bad()) throw std::runtime_error("GLB hash read failed");
    std::string result;
    constexpr char hex[] = "0123456789abcdef";
    for (auto byte : digest.finish()) {
        result.push_back(hex[byte >> 4]);
        result.push_back(hex[byte & 15]);
    }
    return result;
}
}
