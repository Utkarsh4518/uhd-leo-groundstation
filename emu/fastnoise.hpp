#pragma once
#include <complex>
#include <cstddef>
#include <cstdint>

// 8-lane vectorised complex AWGN, CN(0, sigma2). See fastnoise.cpp.
struct FastNoise
{
    explicit FastNoise(uint64_t seed = 1);
    void cgauss(std::complex<float>* out, size_t n, float sigma2);
    alignas(32) uint32_t s[4][8];
};
