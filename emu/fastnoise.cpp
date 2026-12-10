// Vectorised complex Gaussian noise for chanemu.
//
// 8 independent xoshiro128+ streams (one per SIMD lane, so the integer RNG
// vectorises) feed Box-Muller. This file is compiled with -ffast-math so GCC
// can call glibc's vector math (libmvec: 8-wide logf/sinf/cosf under AVX2).
// It is a separate translation unit on purpose: chanemu.cpp uses NaN as "not
// set", which -ffast-math would break.
#include "fastnoise.hpp"

#include <cmath>

namespace {
constexpr int L = 8;
inline uint32_t rotl(uint32_t x, int k) { return (x << k) | (x >> (32 - k)); }
} // namespace

FastNoise::FastNoise(uint64_t seed)
{
    // seed each lane differently with splitmix64
    uint64_t z = seed;
    auto next = [&]() {
        z += 0x9E3779B97F4A7C15ull;
        uint64_t x = z;
        x = (x ^ (x >> 30)) * 0xBF58476D1CE4E5B9ull;
        x = (x ^ (x >> 27)) * 0x94D049BB133111EBull;
        return x ^ (x >> 31);
    };
    for (int w = 0; w < 4; w++)
        for (int k = 0; k < L; k++)
            s[w][k] = uint32_t(next()) | 1u;
}

void FastNoise::cgauss(std::complex<float>* out, size_t n, float sigma2)
{
    const float sc = std::sqrt(sigma2 / 2.0f);
    float* of      = reinterpret_cast<float*>(out);
    size_t i       = 0;
    for (; i + L <= n; i += L) {
        alignas(32) float u1[L], u2[L];
#pragma omp simd
        for (int k = 0; k < L; k++) {
            // two xoshiro128+ draws per lane
            uint32_t r1 = s[0][k] + s[3][k];
            uint32_t t  = s[1][k] << 9;
            s[2][k] ^= s[0][k];
            s[3][k] ^= s[1][k];
            s[1][k] ^= s[2][k];
            s[0][k] ^= s[3][k];
            s[2][k] ^= t;
            s[3][k] = rotl(s[3][k], 11);
            uint32_t r2 = s[0][k] + s[3][k];
            t           = s[1][k] << 9;
            s[2][k] ^= s[0][k];
            s[3][k] ^= s[1][k];
            s[1][k] ^= s[2][k];
            s[0][k] ^= s[3][k];
            s[2][k] ^= t;
            s[3][k] = rotl(s[3][k], 11);
            u1[k] = float(r1 >> 8) * (1.0f / 16777216.0f) + (0.5f / 16777216.0f); // (0,1)
            u2[k] = float(r2 >> 8) * (1.0f / 16777216.0f);
        }
#pragma omp simd
        for (int k = 0; k < L; k++) {
            const float r  = std::sqrt(-2.0f * std::log(u1[k])) * sc;
            const float ph = 6.28318530718f * u2[k];
            of[2 * (i + k)]     = r * std::cos(ph);
            of[2 * (i + k) + 1] = r * std::sin(ph);
        }
    }
    for (; i < n; i++) { // tail: lane 0
        uint32_t r1 = s[0][0] + s[3][0];
        uint32_t t  = s[1][0] << 9;
        s[2][0] ^= s[0][0];
        s[3][0] ^= s[1][0];
        s[1][0] ^= s[2][0];
        s[0][0] ^= s[3][0];
        s[2][0] ^= t;
        s[3][0] = rotl(s[3][0], 11);
        const float a = float(r1 >> 8) * (1.0f / 16777216.0f) + (0.5f / 16777216.0f);
        const float b = float((r1 * 2654435761u) >> 8) * (1.0f / 16777216.0f);
        const float r = std::sqrt(-2.0f * std::log(a)) * sc;
        out[i]        = std::complex<float>(r * std::cos(6.28318530718f * b), r * std::sin(6.28318530718f * b));
    }
}
