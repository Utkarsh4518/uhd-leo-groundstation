// chanemu: real-time LEO channel emulator for complex baseband IQ (cf32).
//
// Applies, sample by sample, the channel of a satellite pass computed by
// tools/leo_pass.py (results/week6/*.csv):
//   1. propagation delay  - ring buffer + 4-tap cubic Lagrange fractional delay
//   2. Doppler shift      - NCO mixer; frequency held per block, 8 parallel
//                           rotator lanes (SIMD) or per-sample sincos (baseline)
//   3. path-loss gain     - signal scaled by -(FSPL(t) - FSPL_min)
//   4. noise              - AWGN at a fixed level -> SNR follows the pass
//   5. RFI                - CW or pulsed CW interferer at an offset and INR
//
// I/O: cf32 (interleaved float32 I,Q) from a file or stdin to a file/stdout.
// Reports throughput, ns/sample per stage and per-block processing time.
//
//   chanemu --in x.cf32 --out y.cf32 --fs 480000 --profile results/week6/ao73.csv
//           --t0 -300 --snr-ref-db 20 --rfi cw:25000:10 --stats s.json
// (The delay line needs delays of at least 2 samples; LEO delays are thousands.)
//
// Test/benchmark switches: --const-doppler HZ, --const-delay-s S (instead of a
// profile), --no-doppler/--no-delay/--no-gain, --mixer simd|sincos, --loop N
// (repeat the input N times), --block N.

#include <algorithm>
#include <chrono>
#include <cmath>
#include <complex>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

#include "fastnoise.hpp"

using cf = std::complex<float>;
using clk = std::chrono::steady_clock;

namespace {

double seconds_since(clk::time_point t0)
{
    return std::chrono::duration<double>(clk::now() - t0).count();
}

// ---------------------------------------------------------------- profile ---
struct Profile
{
    std::vector<double> t, doppler, delay_s, fspl;
    double fspl_min = 0;

    bool load(const std::string& path)
    {
        std::ifstream f(path);
        if (!f)
            return false;
        std::string line;
        std::getline(f, line);
        std::vector<std::string> cols;
        {
            std::stringstream ss(line);
            std::string c;
            while (std::getline(ss, c, ','))
                cols.push_back(c);
        }
        auto idx = [&](const std::string& name) {
            auto it = std::find(cols.begin(), cols.end(), name);
            if (it == cols.end()) {
                std::fprintf(stderr, "chanemu: profile lacks column %s\n", name.c_str());
                std::exit(2);
            }
            return int(it - cols.begin());
        };
        const int it = idx("t_from_tca_s"), id = idx("doppler_hz"), il = idx("delay_ms"),
                  ip = idx("fspl_db");
        while (std::getline(f, line)) {
            std::vector<std::string> v;
            std::stringstream ss(line);
            std::string c;
            while (std::getline(ss, c, ','))
                v.push_back(c);
            if (int(v.size()) <= std::max({it, id, il, ip}))
                continue;
            t.push_back(std::stod(v[it]));
            doppler.push_back(std::stod(v[id]));
            delay_s.push_back(std::stod(v[il]) * 1e-3);
            fspl.push_back(std::stod(v[ip]));
        }
        if (t.size() < 2)
            return false;
        fspl_min = *std::min_element(fspl.begin(), fspl.end());
        return true;
    }
    // linear interpolation, clamped to the pass
    double at(const std::vector<double>& y, double tt) const
    {
        if (tt <= t.front())
            return y.front();
        if (tt >= t.back())
            return y.back();
        size_t k = std::upper_bound(t.begin(), t.end(), tt) - t.begin();
        double a = (tt - t[k - 1]) / (t[k] - t[k - 1]);
        return y[k - 1] + a * (y[k] - y[k - 1]);
    }
};

// ------------------------------------------------------------------ RNG -----
struct FastGauss
{ // xoshiro128+ and Box-Muller: much faster than std::normal_distribution
    uint32_t s[4] = {0x9E3779B9u, 0x243F6A88u, 0xB7E15162u, 0x6A09E667u};
    static uint32_t rotl(uint32_t x, int k) { return (x << k) | (x >> (32 - k)); }
    uint32_t next()
    {
        const uint32_t r = s[0] + s[3], t = s[1] << 9;
        s[2] ^= s[0];
        s[3] ^= s[1];
        s[1] ^= s[2];
        s[0] ^= s[3];
        s[2] ^= t;
        s[3] = rotl(s[3], 11);
        return r;
    }
    float uniform() { return (next() >> 8) * (1.0f / 16777216.0f) + 1e-12f; }
    // fill n complex samples with CN(0, sigma2)
    void cgauss(cf* out, size_t n, float sigma2)
    {
        const float sc = std::sqrt(sigma2 / 2.0f);
        for (size_t i = 0; i < n; i++) {
            float u1 = uniform(), u2 = uniform();
            float r = std::sqrt(-2.0f * std::log(u1)) * sc;
            float ph = 6.28318530718f * u2;
            out[i] = cf(r * std::cos(ph), r * std::sin(ph));
        }
    }
};

// ---------------------------------------------------------------- mixer -----
// Multiply x[0..n) by exp(j*(phase + k*w)), k = 0..n-1; returns the end phase.
// SIMD version: 8 independent rotator lanes, each advanced by exp(j*8w);
// lanes are re-seeded from exact sin/cos every block, so there is no drift.
double mix_simd(cf* x, size_t n, double phase, double w)
{
    constexpr int L = 8;
    alignas(32) float pr[L], pi[L];
    for (int k = 0; k < L; k++) {
        pr[k] = float(std::cos(phase + k * w));
        pi[k] = float(std::sin(phase + k * w));
    }
    const float sr = float(std::cos(L * w)), si = float(std::sin(L * w));
    float* xf    = reinterpret_cast<float*>(x);
    size_t i     = 0;
    for (; i + L <= n; i += L) {
        alignas(32) float xr[L], xi[L];
#pragma omp simd
        for (int k = 0; k < L; k++) {
            xr[k] = xf[2 * (i + k)];
            xi[k] = xf[2 * (i + k) + 1];
        }
#pragma omp simd
        for (int k = 0; k < L; k++) {
            const float yr = xr[k] * pr[k] - xi[k] * pi[k];
            const float yi = xr[k] * pi[k] + xi[k] * pr[k];
            xf[2 * (i + k)]     = yr;
            xf[2 * (i + k) + 1] = yi;
            const float nr = pr[k] * sr - pi[k] * si;
            pi[k]          = pr[k] * si + pi[k] * sr;
            pr[k]          = nr;
        }
    }
    for (; i < n; i++) // tail
        x[i] *= std::polar(1.0f, float(phase + double(i) * w));
    return std::fmod(phase + double(n) * w, 2 * M_PI);
}

// Baseline: exact sin/cos for every sample.
double mix_sincos(cf* x, size_t n, double phase, double w)
{
    for (size_t i = 0; i < n; i++)
        x[i] *= cf(float(std::cos(phase + double(i) * w)), float(std::sin(phase + double(i) * w)));
    return std::fmod(phase + double(n) * w, 2 * M_PI);
}

// ------------------------------------------------------------- delay line ---
// Ring buffer + cubic Lagrange interpolation. Delay is given in samples per
// output sample (linear ramp across the block).
struct DelayLine
{
    std::vector<cf> buf;
    size_t mask = 0, wpos = 0, size = 0;

    void init(double max_delay_samples, size_t block = 0)
    {
        size_t n = 1;
        while (n < size_t(max_delay_samples) + block + 16)
            n <<= 1;
        size = n;
        buf.assign(2 * n, cf(0, 0)); // mirrored: [0,n) and [n,2n) hold the same samples
        mask = n - 1;
    }

    // Block mode: the delay d (samples) is held for the whole block, so the
    // 4 Lagrange coefficients are fixed and the filter runs over contiguous
    // memory (vectorised). The mirror copy means a block's reads never wrap.
    // Error vs the per-sample ramp: the delay drift within one block (LEO:
    // <= 23 us/s * 8.5 ms = 0.2 ns, i.e. 1e-4 samples at 480 kSps).
    void process_block(const cf* in, cf* out, size_t n, double d)
    {
        // write the block twice (positions w and w+size)
        for (size_t i = 0; i < n; i++) {
            const size_t w = (wpos + i) & mask;
            buf[w] = in[i];
            buf[w + size] = in[i];
        }
        const double pos0 = double(wpos) - d;
        const int64_t ip0 = int64_t(std::floor(pos0));
        const float mu    = float(pos0 - double(ip0));
        const float c0 = -mu * (mu - 1) * (mu - 2) / 6.0f;
        const float c1 = (mu + 1) * (mu - 1) * (mu - 2) / 2.0f;
        const float c2 = -(mu + 1) * mu * (mu - 2) / 2.0f;
        const float c3 = (mu + 1) * mu * (mu - 1) / 6.0f;
        const float* b = reinterpret_cast<const float*>(buf.data() + ((ip0 - 1) & int64_t(mask)));
        float* o       = reinterpret_cast<float*>(out);
#pragma omp simd
        for (size_t k = 0; k < 2 * n; k++)
            o[k] = c0 * b[k] + c1 * b[k + 2] + c2 * b[k + 4] + c3 * b[k + 6];
        wpos += n;
    }
    // in -> out, delay ramps linearly from d0 to d1 (samples) over the block
    void process(const cf* in, cf* out, size_t n, double d0, double d1)
    {
        const double dd = (d1 - d0) / double(n);
        for (size_t i = 0; i < n; i++) {
            buf[wpos & mask] = in[i];
            const double d   = d0 + dd * double(i);
            const double pos = double(wpos) - d; // fractional read position
            const int64_t ip = int64_t(std::floor(pos));
            const float mu   = float(pos - double(ip));
            // 4 taps at ip-1, ip, ip+1, ip+2 (cubic Lagrange)
            const cf xm1 = buf[(ip - 1) & mask], x0 = buf[ip & mask], x1 = buf[(ip + 1) & mask],
                     x2 = buf[(ip + 2) & mask];
            const float c0 = -mu * (mu - 1) * (mu - 2) / 6.0f;
            const float c1 = (mu + 1) * (mu - 1) * (mu - 2) / 2.0f;
            const float c2 = -(mu + 1) * mu * (mu - 2) / 2.0f;
            const float c3 = (mu + 1) * mu * (mu - 1) / 6.0f;
            out[i] = c0 * xm1 + c1 * x0 + c2 * x1 + c3 * x2;
            buf[(wpos & mask) + size] = in[i]; // keep the mirror valid for block mode
            wpos++;
        }
    }
};

struct Rfi
{
    bool on = false;
    double offset_hz = 0, inr_db = 0, duty = 1.0, period_s = 1.0;
};

Rfi parse_rfi(const std::string& s)
{ // cw:OFFSET_HZ:INR_DB[:DUTY:PERIOD_S]
    Rfi r;
    std::vector<std::string> p;
    std::stringstream ss(s);
    std::string c;
    while (std::getline(ss, c, ':'))
        p.push_back(c);
    if (p.size() < 3 || p[0] != "cw") {
        std::fprintf(stderr, "chanemu: --rfi cw:OFFSET_HZ:INR_DB[:DUTY:PERIOD_S]\n");
        std::exit(2);
    }
    r.on        = true;
    r.offset_hz = std::stod(p[1]);
    r.inr_db    = std::stod(p[2]);
    if (p.size() >= 5) {
        r.duty     = std::stod(p[3]);
        r.period_s = std::stod(p[4]);
    }
    return r;
}

double percentile(std::vector<double> v, double q)
{
    if (v.empty())
        return 0;
    std::sort(v.begin(), v.end());
    return v[std::min(v.size() - 1, size_t(q * double(v.size())))];
}

} // namespace

int main(int argc, char** argv)
{
    std::string in_path = "-", out_path = "-", profile_path, stats_path, mixer = "simd";
    std::string delay_mode = "block", noise_mode = "simd"; // block|exact, simd|scalar
    uint64_t seed = 12345; // noise seed (--seed): independent trials
    double fs = 480e3, t0 = 0, time_scale = 1.0, snr_ref_db = NAN, const_doppler = NAN,
           const_delay = NAN, doppler_scale = 1.0;
    size_t block = 4096;
    int loops     = 1;
    bool use_doppler = true, use_delay = true, use_gain = true;
    Rfi rfi;

    for (int i = 1; i < argc; i++) {
        std::string k = argv[i];
        auto v        = [&]() -> std::string {
            if (i + 1 >= argc) {
                std::fprintf(stderr, "chanemu: %s needs a value\n", k.c_str());
                std::exit(2);
            }
            return argv[++i];
        };
        if (k == "--in") in_path = v();
        else if (k == "--out") out_path = v();
        else if (k == "--fs") fs = std::stod(v());
        else if (k == "--profile") profile_path = v();
        else if (k == "--t0") t0 = std::stod(v());
        else if (k == "--time-scale") time_scale = std::stod(v());
        else if (k == "--doppler-scale") doppler_scale = std::stod(v());
        else if (k == "--snr-ref-db") snr_ref_db = std::stod(v());
        else if (k == "--const-doppler") const_doppler = std::stod(v());
        else if (k == "--const-delay-s") const_delay = std::stod(v());
        else if (k == "--rfi") rfi = parse_rfi(v());
        else if (k == "--block") block = std::stoul(v());
        else if (k == "--loop") loops = std::stoi(v());
        else if (k == "--mixer") mixer = v();
        else if (k == "--delay-mode") delay_mode = v();
        else if (k == "--noise") noise_mode = v();
        else if (k == "--seed") seed = std::stoull(v());
        else if (k == "--no-doppler") use_doppler = false;
        else if (k == "--no-delay") use_delay = false;
        else if (k == "--no-gain") use_gain = false;
        else if (k == "--stats") stats_path = v();
        else {
            std::fprintf(stderr, "chanemu: unknown option %s\n", k.c_str());
            return 2;
        }
    }

    Profile prof;
    const bool have_prof = !profile_path.empty();
    if (have_prof && !prof.load(profile_path)) {
        std::fprintf(stderr, "chanemu: cannot read profile %s\n", profile_path.c_str());
        return 2;
    }

    // ---- input (read fully; --loop repeats it) ----
    std::vector<cf> input;
    {
        std::FILE* f = in_path == "-" ? stdin : std::fopen(in_path.c_str(), "rb");
        if (!f) {
            std::perror("chanemu: input");
            return 1;
        }
        std::vector<cf> tmp(1 << 16);
        size_t r;
        while ((r = std::fread(tmp.data(), sizeof(cf), tmp.size(), f)) > 0)
            input.insert(input.end(), tmp.begin(), tmp.begin() + r);
        if (f != stdin)
            std::fclose(f);
    }
    if (input.empty()) {
        std::fprintf(stderr, "chanemu: empty input\n");
        return 1;
    }
    std::FILE* fo = out_path == "-" ? stdout : std::fopen(out_path.c_str(), "wb");
    if (!fo) {
        std::perror("chanemu: output");
        return 1;
    }

    // ---- set-up ----
    double max_delay_s = 0;
    if (have_prof)
        max_delay_s = *std::max_element(prof.delay_s.begin(), prof.delay_s.end());
    if (!std::isnan(const_delay))
        max_delay_s = const_delay;
    DelayLine dl;
    dl.init(max_delay_s * fs + 8, block);

    double sig_power = 0;
    for (const auto& z : input)
        sig_power += std::norm(z);
    sig_power /= double(input.size());
    const bool add_noise = !std::isnan(snr_ref_db);
    // noise power fixed so that SNR = snr_ref at the strongest point (FSPL_min)
    const float noise_power = add_noise ? float(sig_power / std::pow(10.0, snr_ref_db / 10)) : 0.0f;
    const float rfi_amp =
        rfi.on ? std::sqrt((add_noise ? noise_power : float(sig_power)) * float(std::pow(10.0, rfi.inr_db / 10)))
               : 0.0f;
    FastGauss rng;
    FastNoise vrng(seed);
    rng.s[0] ^= uint32_t(seed * 0x9E3779B97F4A7C15ull); // scalar generator: different stream per seed too

    const size_t total = input.size() * size_t(std::max(loops, 1));
    std::vector<cf> a(block), b(block), noise(block), tone(block);
    double phase = 0, rfi_phase = 0;
    double t_mix = 0, t_delay = 0, t_gain = 0, t_noise = 0, t_rfi = 0, t_io = 0;
    std::vector<double> block_us;
    block_us.reserve(total / block + 1);
    double min_dop = 1e18, max_dop = -1e18;

    const auto t_start = clk::now();
    for (size_t pos = 0; pos < total; pos += block) {
        const size_t n  = std::min(block, total - pos);
        const auto tb0  = clk::now();
        for (size_t i = 0; i < n; i++)
            a[i] = input[(pos + i) % input.size()];
        // channel time of this block (start, end)
        const double ta = t0 + double(pos) / fs * time_scale;
        const double tb = t0 + double(pos + n) / fs * time_scale;

        auto tc = clk::now();
        // 1. delay
        if (use_delay && (have_prof || !std::isnan(const_delay))) {
            const double d0 = (have_prof ? prof.at(prof.delay_s, ta) : const_delay) * fs;
            const double d1 = (have_prof ? prof.at(prof.delay_s, tb) : const_delay) * fs;
            if (delay_mode == "exact")
                dl.process(a.data(), b.data(), n, d0, d1);
            else
                dl.process_block(a.data(), b.data(), n, 0.5 * (d0 + d1));
            std::swap(a, b);
        }
        t_delay += seconds_since(tc);

        // 2. Doppler: frequency at the block centre (changes < 0.1 Hz per block)
        tc = clk::now();
        if (use_doppler && (have_prof || !std::isnan(const_doppler))) {
            const double f = doppler_scale *
                             (have_prof ? prof.at(prof.doppler, 0.5 * (ta + tb)) : const_doppler);
            min_dop = std::min(min_dop, f);
            max_dop = std::max(max_dop, f);
            const double w = 2 * M_PI * f / fs;
            phase = (mixer == "sincos") ? mix_sincos(a.data(), n, phase, w)
                                        : mix_simd(a.data(), n, phase, w);
        }
        t_mix += seconds_since(tc);

        // 3. path-loss gain (relative to the strongest point of the pass)
        tc = clk::now();
        if (use_gain && have_prof) {
            const float g0 = float(std::pow(10.0, -(prof.at(prof.fspl, ta) - prof.fspl_min) / 20));
            const float g1 = float(std::pow(10.0, -(prof.at(prof.fspl, tb) - prof.fspl_min) / 20));
            const float dg = (g1 - g0) / float(n);
            for (size_t i = 0; i < n; i++)
                a[i] *= g0 + dg * float(i);
        }
        t_gain += seconds_since(tc);

        // 4. noise
        tc = clk::now();
        if (add_noise) {
            if (noise_mode == "scalar")
                rng.cgauss(noise.data(), n, noise_power);
            else
                vrng.cgauss(noise.data(), n, noise_power);
            for (size_t i = 0; i < n; i++)
                a[i] += noise[i];
        }
        t_noise += seconds_since(tc);

        // 5. RFI (CW, optionally pulsed), generated with the same SIMD rotator
        tc = clk::now();
        if (rfi.on) {
            const double tt = double(pos) / fs; // pulsing follows wall-clock signal time
            const bool active = std::fmod(tt, rfi.period_s) < rfi.duty * rfi.period_s;
            std::fill(tone.begin(), tone.begin() + n, cf(rfi_amp, 0));
            rfi_phase = mix_simd(tone.data(), n, rfi_phase, 2 * M_PI * rfi.offset_hz / fs);
            if (active)
                for (size_t i = 0; i < n; i++)
                    a[i] += tone[i];
        }
        t_rfi += seconds_since(tc);

        block_us.push_back(seconds_since(tb0) * 1e6);
        tc = clk::now();
        std::fwrite(a.data(), sizeof(cf), n, fo);
        t_io += seconds_since(tc);
    }
    const double wall = seconds_since(t_start);
    if (fo != stdout)
        std::fclose(fo);

    const double ns = 1e9 / double(total);
    char json[1600];
    std::snprintf(json, sizeof(json),
        "{\"samples\": %zu, \"fs\": %.0f, \"block\": %zu, \"mixer\": \"%s\", \"delay_mode\": \"%s\", "
        "\"noise_mode\": \"%s\", \"wall_s\": %.4f, "
        "\"throughput_msps\": %.2f, \"realtime_factor\": %.1f, "
        "\"cpu_pct_of_core_at_fs\": %.2f, \"cpu_pct_per_msps\": %.3f, "
        "\"ns_per_sample\": {\"delay\": %.2f, \"doppler\": %.2f, \"gain\": %.2f, \"noise\": %.2f, "
        "\"rfi\": %.2f, \"io\": %.2f}, "
        "\"block_proc_us\": {\"p50\": %.1f, \"p99\": %.1f, \"max\": %.1f}, "
        "\"added_latency_ms\": {\"buffering\": %.3f, \"processing_p99\": %.4f}, "
        "\"doppler_hz_range\": [%.1f, %.1f], \"snr_ref_db\": %s, \"rfi\": \"%s\"}",
        total, fs, block, mixer.c_str(), delay_mode.c_str(), noise_mode.c_str(), wall,
        double(total) / wall / 1e6,
        double(total) / wall / fs,
        100.0 * fs / (double(total) / wall), // % of one core needed to keep up at fs
        100.0 / (double(total) / wall / 1e6), // % of one core per Msps
        t_delay * ns, t_mix * ns, t_gain * ns, t_noise * ns, t_rfi * ns, t_io * ns,
        percentile(block_us, 0.5), percentile(block_us, 0.99), percentile(block_us, 1.0),
        1e3 * double(block) / fs, percentile(block_us, 0.99) / 1e3,
        min_dop > max_dop ? 0.0 : min_dop, min_dop > max_dop ? 0.0 : max_dop,
        add_noise ? std::to_string(snr_ref_db).c_str() : "null",
        rfi.on ? ("cw " + std::to_string(rfi.offset_hz) + " Hz, INR " + std::to_string(rfi.inr_db) + " dB").c_str()
               : "off");
    std::fprintf(stderr, "chanemu stats: %s\n", json);
    if (!stats_path.empty())
        std::ofstream(stats_path) << json << "\n";
    return 0;
}
