// gpudsp: week-10 GPU experiments on the RTX 5050 (Blackwell, sm_120) in WSL2.
//
//   gpudsp mix    --in x.cf32 --out y.cf32 --fs 480000 --doppler 5000
//       Doppler mixer on the GPU (validated against emu/chanemu).
//   gpudsp detect --in x.cf32 --fs 480000 [--nfft 4096] [--k 20]
//       FFT RFI detector: batched cuFFT frames; a bin is flagged when its power
//       exceeds k x the frame's mean power. Prints per-frame results summary.
//   gpudsp bench  --mem pageable|pinned|mapped [--chunk 1048576] [--total 268435456]
//       Pipeline per chunk: host->device, mix, FFT detect, device->host (mixed
//       samples + detections). Reports GB/s per copy direction, kernel time and
//       end-to-end Msps, i.e. the copy cost per Msps.
//
// Memory modes:
//   pageable  malloc'd host buffers + cudaMemcpy (the driver stages through a
//             pinned bounce buffer)
//   pinned    cudaMallocHost + cudaMemcpyAsync on 2 streams (copies overlap kernels)
//   mapped    cudaHostAlloc(..., cudaHostAllocMapped): kernels read/write host
//             memory directly over PCIe (zero-copy), no explicit copies

#include <cuda_runtime.h>
#include <cufft.h>

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <string>
#include <vector>

#define CK(x)                                                                         \
    do {                                                                              \
        cudaError_t e_ = (x);                                                         \
        if (e_ != cudaSuccess) {                                                      \
            std::fprintf(stderr, "CUDA error %s at %s:%d\n", cudaGetErrorString(e_), \
                __FILE__, __LINE__);                                                  \
            std::exit(1);                                                             \
        }                                                                             \
    } while (0)
#define CF(x)                                                                         \
    do {                                                                              \
        cufftResult r_ = (x);                                                         \
        if (r_ != CUFFT_SUCCESS) {                                                    \
            std::fprintf(stderr, "cuFFT error %d at %s:%d\n", int(r_), __FILE__, __LINE__); \
            std::exit(1);                                                             \
        }                                                                             \
    } while (0)

using clk = std::chrono::steady_clock;

// ------------------------------------------------------------------ kernels ---
// NCO phase as a 64-bit fraction of a turn: phase_i = phase0 + i*step wraps
// modulo 2^64 by itself, so there is no drift and no floating-point reduction.
// The top 32 bits become a float angle in half-turns for sincospif.
// The mixed sample goes to y (device) and, if h != nullptr, also to h
// (host memory mapped into the GPU: the zero-copy output).
__global__ void mix_kernel(const float2* __restrict__ x, float2* __restrict__ y,
    float2* __restrict__ h, size_t n, unsigned long long phase0, unsigned long long step)
{
    size_t i = blockIdx.x * size_t(blockDim.x) + threadIdx.x;
    if (i >= n)
        return;
    const unsigned long long ph = phase0 + step * (unsigned long long)i;
    float s, c;
    sincospif(float(unsigned(ph >> 32)) * (2.0f / 4294967296.0f), &s, &c);
    float2 v = x[i];
    float2 r = make_float2(v.x * c - v.y * s, v.x * s + v.y * c);
    y[i]     = r;
    if (h)
        h[i] = r;
}

// The same mixer with the phase computed in FP64 per sample (--nco fp64), to
// measure what double precision costs on a consumer GPU (FP64 = 1/64 rate).
__global__ void mix_kernel_fp64(const float2* __restrict__ x, float2* __restrict__ y,
    float2* __restrict__ h, size_t n, double phase0, double w)
{
    size_t i = blockIdx.x * size_t(blockDim.x) + threadIdx.x;
    if (i >= n)
        return;
    double ph = fmod(phase0 + w * double(i), 6.283185307179586);
    float s, c;
    sincosf(float(ph), &s, &c);
    float2 v = x[i];
    float2 r = make_float2(v.x * c - v.y * s, v.x * s + v.y * c);
    y[i]     = r;
    if (h)
        h[i] = r;
}

// frequency (cycles per sample) -> 64-bit NCO step
inline unsigned long long nco_step(double cycles_per_sample)
{
    double f = cycles_per_sample - std::floor(cycles_per_sample);
    return (unsigned long long)(f * 18446744073709551616.0);
}

// One block per FFT frame: mean power, strongest bin; flag if max > k * mean.
// out[f] = {max_bin, max_power/mean_power, flagged}
__global__ void detect_kernel(const float2* __restrict__ X, int nfft, float k, float3* out)
{
    extern __shared__ float sm[];
    float* ssum = sm;                       // blockDim floats
    float* smax = sm + blockDim.x;          // blockDim floats
    int* sidx   = (int*)(sm + 2 * blockDim.x);
    const float2* fr = X + size_t(blockIdx.x) * nfft;
    float sum = 0.f, mx = -1.f;
    int mi = 0;
    for (int b = threadIdx.x; b < nfft; b += blockDim.x) {
        float2 v = fr[b];
        float p  = v.x * v.x + v.y * v.y;
        sum += p;
        if (p > mx) {
            mx = p;
            mi = b;
        }
    }
    ssum[threadIdx.x] = sum;
    smax[threadIdx.x] = mx;
    sidx[threadIdx.x] = mi;
    __syncthreads();
    for (int s = blockDim.x / 2; s > 0; s >>= 1) {
        if (threadIdx.x < s) {
            ssum[threadIdx.x] += ssum[threadIdx.x + s];
            if (smax[threadIdx.x + s] > smax[threadIdx.x]) {
                smax[threadIdx.x] = smax[threadIdx.x + s];
                sidx[threadIdx.x] = sidx[threadIdx.x + s];
            }
        }
        __syncthreads();
    }
    if (threadIdx.x == 0) {
        float mean = ssum[0] / nfft;
        float ratio = smax[0] / fmaxf(mean, 1e-30f);
        out[blockIdx.x] = make_float3(float(sidx[0]), ratio, ratio > k ? 1.f : 0.f);
    }
}

// --------------------------------------------------------------- helpers ---
struct Args
{
    std::string mode, in, out, mem = "pinned", nco = "int";
    double fs = 480e3, doppler = 0;
    int nfft = 4096, slots = 2;
    float k = 20.f;
    size_t chunk = size_t(1) << 20, total = size_t(1) << 28;
};

Args parse(int argc, char** argv)
{
    Args a;
    if (argc < 2) {
        std::fprintf(stderr, "usage: gpudsp mix|detect|bench [options]\n");
        std::exit(2);
    }
    a.mode = argv[1];
    for (int i = 2; i < argc; i++) {
        std::string k = argv[i];
        auto v = [&]() { return std::string(argv[++i]); };
        if (k == "--in") a.in = v();
        else if (k == "--out") a.out = v();
        else if (k == "--fs") a.fs = std::stod(v());
        else if (k == "--doppler") a.doppler = std::stod(v());
        else if (k == "--nfft") a.nfft = std::stoi(v());
        else if (k == "--k") a.k = std::stof(v());
        else if (k == "--mem") a.mem = v();
        else if (k == "--nco") a.nco = v();
        else if (k == "--slots") a.slots = std::max(1, std::min(2, std::stoi(v())));
        else if (k == "--chunk") a.chunk = std::stoull(v());
        else if (k == "--total") a.total = std::stoull(v());
        else {
            std::fprintf(stderr, "unknown option %s\n", k.c_str());
            std::exit(2);
        }
    }
    return a;
}

std::vector<float2> read_cf32(const std::string& path)
{
    FILE* f = std::fopen(path.c_str(), "rb");
    if (!f) {
        std::perror("gpudsp: input");
        std::exit(1);
    }
    std::fseek(f, 0, SEEK_END);
    size_t n = size_t(std::ftell(f)) / sizeof(float2);
    std::fseek(f, 0, SEEK_SET);
    std::vector<float2> v(n);
    if (std::fread(v.data(), sizeof(float2), n, f) != n) {
        std::fprintf(stderr, "gpudsp: short read\n");
        std::exit(1);
    }
    std::fclose(f);
    return v;
}

double ms_since(clk::time_point t0)
{
    return std::chrono::duration<double, std::milli>(clk::now() - t0).count();
}

// ------------------------------------------------------------------- modes ---
int run_mix(const Args& a)
{
    auto x = read_cf32(a.in);
    size_t n = x.size();
    float2 *dx, *dy;
    CK(cudaMalloc(&dx, n * sizeof(float2)));
    CK(cudaMalloc(&dy, n * sizeof(float2)));
    CK(cudaMemcpy(dx, x.data(), n * sizeof(float2), cudaMemcpyHostToDevice));
    if (a.nco == "fp64")
        mix_kernel_fp64<<<unsigned((n + 255) / 256), 256>>>(dx, dy, nullptr, n, 0.0,
            2 * M_PI * a.doppler / a.fs);
    else
        mix_kernel<<<unsigned((n + 255) / 256), 256>>>(dx, dy, nullptr, n, 0ULL,
            nco_step(a.doppler / a.fs));
    CK(cudaGetLastError());
    CK(cudaMemcpy(x.data(), dy, n * sizeof(float2), cudaMemcpyDeviceToHost));
    FILE* f = std::fopen(a.out.c_str(), "wb");
    std::fwrite(x.data(), sizeof(float2), n, f);
    std::fclose(f);
    cudaFree(dx);
    cudaFree(dy);
    std::fprintf(stderr, "gpudsp mix: %zu samples, %.1f Hz\n", n, a.doppler);
    return 0;
}

int run_detect(const Args& a)
{
    auto x = read_cf32(a.in);
    int frames = int(x.size() / a.nfft);
    size_t n = size_t(frames) * a.nfft;
    float2* dx;
    float3* dout;
    CK(cudaMalloc(&dx, n * sizeof(float2)));
    CK(cudaMalloc(&dout, frames * sizeof(float3)));
    CK(cudaMemcpy(dx, x.data(), n * sizeof(float2), cudaMemcpyHostToDevice));
    cufftHandle plan;
    CF(cufftPlan1d(&plan, a.nfft, CUFFT_C2C, frames));
    CF(cufftExecC2C(plan, (cufftComplex*)dx, (cufftComplex*)dx, CUFFT_FORWARD));
    const int T = 256;
    detect_kernel<<<frames, T, T * (2 * sizeof(float) + sizeof(int))>>>(dx, a.nfft, a.k, dout);
    CK(cudaGetLastError());
    std::vector<float3> out(frames);
    CK(cudaMemcpy(out.data(), dout, frames * sizeof(float3), cudaMemcpyDeviceToHost));
    int flagged = 0;
    double mean_ratio = 0, mean_f = 0;
    for (auto& o : out) {
        flagged += int(o.z);
        mean_ratio += o.y;
        int b = int(o.x);
        double f = (b < a.nfft / 2 ? b : b - a.nfft) * a.fs / a.nfft;
        mean_f += o.z ? f : 0;
    }
    std::printf("{\"frames\": %d, \"flagged\": %d, \"flagged_frac\": %.4f, \"mean_peak_to_mean\": %.2f, "
                "\"mean_flagged_freq_hz\": %.1f, \"bin_hz\": %.3f}\n",
        frames, flagged, double(flagged) / frames, mean_ratio / frames,
        flagged ? mean_f / flagged : 0.0, a.fs / a.nfft);
    cufftDestroy(plan);
    cudaFree(dx);
    cudaFree(dout);
    return 0;
}

int run_bench(const Args& a)
{
    const size_t C = a.chunk, chunks = std::max<size_t>(1, a.total / a.chunk);
    const int frames  = int(C / a.nfft);
    const size_t B    = C * sizeof(float2);
    const size_t Bdet = frames * sizeof(float3);
    const bool mapped = a.mem == "mapped", pinned = a.mem == "pinned";
    if (!mapped && !pinned && a.mem != "pageable") {
        std::fprintf(stderr, "--mem pageable|pinned|mapped\n");
        return 2;
    }
    if (frames < 1) {
        std::fprintf(stderr, "--chunk must be at least --nfft\n");
        return 2;
    }
    const int NS = 2; // two buffers/streams: one chunk's copies overlap the other's kernels
    struct Slot
    {
        float2 *hx, *hy;    // host input / output
        float3* hdet;       // host detections
        float2 *dx, *dm;    // device: input, mixed
        float2* dfft;       // device: FFT output
        float2* dy_host;    // mapped mode: device pointer to hy, else nullptr
        float3* ddet;       // device (or mapped) detections
        cudaStream_t st;
        cufftHandle plan;
    } slot[NS];

    for (auto& s : slot) {
        CK(cudaStreamCreate(&s.st));
        s.dy_host = nullptr;
        if (mapped) {
            CK(cudaHostAlloc(&s.hx, B, cudaHostAllocMapped));
            CK(cudaHostAlloc(&s.hy, B, cudaHostAllocMapped));
            CK(cudaHostAlloc(&s.hdet, Bdet, cudaHostAllocMapped));
            CK(cudaHostGetDevicePointer(&s.dx, s.hx, 0));
            CK(cudaHostGetDevicePointer(&s.dy_host, s.hy, 0));
            CK(cudaHostGetDevicePointer(&s.ddet, s.hdet, 0));
        } else {
            if (pinned) {
                CK(cudaMallocHost(&s.hx, B));
                CK(cudaMallocHost(&s.hy, B));
                CK(cudaMallocHost(&s.hdet, Bdet));
            } else {
                s.hx   = (float2*)std::malloc(B);
                s.hy   = (float2*)std::malloc(B);
                s.hdet = (float3*)std::malloc(Bdet);
            }
            CK(cudaMalloc(&s.dx, B));
            CK(cudaMalloc(&s.ddet, Bdet));
        }
        CK(cudaMalloc(&s.dm, B));
        CK(cudaMalloc(&s.dfft, B));
        CF(cufftPlan1d(&s.plan, a.nfft, CUFFT_C2C, frames));
        CF(cufftSetStream(s.plan, s.st));
        for (size_t i = 0; i < C; i++) // test signal: a tone
            s.hx[i] = make_float2(std::cos(0.01f * float(i)), std::sin(0.01f * float(i)));
        std::memset(s.hy, 0, B); // touch every page before timing
        std::memset(s.hdet, 0, Bdet);
    }

    const unsigned long long step = nco_step(5000.0 / 61.44e6);
    const int T                   = 256;
    cudaEvent_t e[5];
    for (auto& ev : e)
        CK(cudaEventCreate(&ev));

    auto chunk_ops = [&](Slot& s, unsigned long long phase, bool timed) {
        if (timed) CK(cudaEventRecord(e[0], s.st));
        if (!mapped)
            CK(cudaMemcpyAsync(s.dx, s.hx, B, cudaMemcpyHostToDevice, s.st));
        if (timed) CK(cudaEventRecord(e[1], s.st));
        if (a.nco == "fp64")
            mix_kernel_fp64<<<unsigned((C + T - 1) / T), T, 0, s.st>>>(s.dx, s.dm, s.dy_host, C, 0.0,
                2 * M_PI * 5000.0 / 61.44e6);
        else
            mix_kernel<<<unsigned((C + T - 1) / T), T, 0, s.st>>>(s.dx, s.dm, s.dy_host, C, phase, step);
        if (timed) CK(cudaEventRecord(e[2], s.st));
        CF(cufftExecC2C(s.plan, (cufftComplex*)s.dm, (cufftComplex*)s.dfft, CUFFT_FORWARD));
        detect_kernel<<<frames, T, T * (2 * sizeof(float) + sizeof(int)), s.st>>>(s.dfft, a.nfft,
            a.k, s.ddet);
        if (timed) CK(cudaEventRecord(e[3], s.st));
        if (!mapped) {
            CK(cudaMemcpyAsync(s.hy, s.dm, B, cudaMemcpyDeviceToHost, s.st));
            CK(cudaMemcpyAsync(s.hdet, s.ddet, Bdet, cudaMemcpyDeviceToHost, s.st));
        }
        if (timed) CK(cudaEventRecord(e[4], s.st));
    };

    // warm-up, then per-stage timing of one chunk run on its own
    chunk_ops(slot[0], 0, false);
    chunk_ops(slot[1], 0, false);
    CK(cudaDeviceSynchronize());
    float t[4] = {0, 0, 0, 0};
    const int reps = 20;
    for (int r = 0; r < reps; r++) {
        chunk_ops(slot[0], 0, true);
        CK(cudaStreamSynchronize(slot[0].st));
        for (int k = 0; k < 4; k++) {
            float ms;
            CK(cudaEventElapsedTime(&ms, e[k], e[k + 1]));
            t[k] += ms / reps;
        }
    }

    // throughput: alternate the two slots
    CK(cudaDeviceSynchronize());
    timespec c0, c1;
    clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &c0);
    auto t0 = clk::now();
    unsigned long long phase = 0;
    for (size_t c = 0; c < chunks; c++) {
        Slot& s = slot[c % size_t(a.slots)];
        CK(cudaStreamSynchronize(s.st)); // its previous results are now in host memory
        chunk_ops(s, phase, false);
        phase += step * (unsigned long long)C;
    }
    CK(cudaDeviceSynchronize());
    const double wall_ms = ms_since(t0);
    clock_gettime(CLOCK_PROCESS_CPUTIME_ID, &c1);
    const double cpu_ms = (c1.tv_sec - c0.tv_sec) * 1e3 + (c1.tv_nsec - c0.tv_nsec) * 1e-6;
    const double samples = double(chunks) * double(C);
    const float t_h2d = t[0], t_mix = t[1], t_fft = t[2], t_d2h = t[3];
    std::printf("{\"nco\": \"%s\", \"mem\": \"%s\", \"chunk\": %zu, \"nfft\": %d, \"chunks\": %zu, \"wall_ms\": %.1f, "
                "\"end_to_end_msps\": %.1f, \"cpu_ns_per_sample\": %.3f, "
                "\"per_chunk_ms\": {\"h2d\": %.4f, \"mix\": %.4f, \"fft_detect\": %.4f, \"d2h\": %.4f}, "
                "\"h2d_gbps\": %.2f, \"d2h_gbps\": %.2f, \"copy_ns_per_sample\": %.3f, "
                "\"compute_ns_per_sample\": %.3f}\n",
        a.nco.c_str(), a.mem.c_str(), C, a.nfft, chunks, wall_ms, samples / wall_ms / 1e3, cpu_ms * 1e6 / samples,
        t_h2d, t_mix, t_fft, t_d2h,
        mapped ? 0.0 : B / (t_h2d * 1e6), mapped ? 0.0 : (B + Bdet) / (t_d2h * 1e6),
        mapped ? 0.0 : (t_h2d + t_d2h) * 1e6 / double(C), (t_mix + t_fft) * 1e6 / double(C));
    return 0;
}

int main(int argc, char** argv)
{
    Args a = parse(argc, argv);
    CK(cudaSetDeviceFlags(cudaDeviceScheduleBlockingSync));
    if (a.mode == "mix") return run_mix(a);
    if (a.mode == "detect") return run_detect(a);
    if (a.mode == "bench") return run_bench(a);
    std::fprintf(stderr, "unknown mode %s\n", a.mode.c_str());
    return 2;
}
