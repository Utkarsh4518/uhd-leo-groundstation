// chdr_gen: C++ CHDR data-plane generator for the UHD MPM simulator.
//
// The Python simulator keeps doing discovery, management and control. When
// UHD starts an RX stream, the simulator launches this process with the
// stream's parameters and it does the data plane: paced CHDR data packets
// plus RFNoC stream flow control (it reads UHD's STRS replies itself).
//
// Socket setup: bind the simulator's port (49153) with SO_REUSEPORT and
// connect() to UHD's data socket. UHD then sees data from the same
// address/port as before, and the kernel delivers UHD's STRS replies (sent
// from that data socket) to this connected socket in preference to the
// simulator's unconnected one. Control traffic from UHD's other sockets
// still reaches Python.
//
// Packets are built with UHD's public CHDR types (uhd/rfnoc/chdr_types.hpp).
// CHDR width 64 bits, little-endian on the wire.

#include <uhd/rfnoc/chdr_types.hpp>

#include <arpa/inet.h>
#include <netinet/in.h>
#include <poll.h>
#include <sys/socket.h>
#include <sys/uio.h>
#include <unistd.h>

#include <algorithm>
#include <atomic>
#include <cerrno>
#include <csignal>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <fstream>
#include <string>
#include <vector>

namespace chdr = uhd::rfnoc::chdr;

namespace {

std::atomic<bool> g_stop{false};
void on_signal(int) { g_stop = true; }

double now_s()
{
    timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return ts.tv_sec + ts.tv_nsec * 1e-9;
}

void sleep_until(double t)
{
    timespec ts;
    ts.tv_sec  = static_cast<time_t>(t);
    ts.tv_nsec = static_cast<long>((t - ts.tv_sec) * 1e9);
    while (clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &ts, nullptr) == EINTR
           && !g_stop) {
    }
}

struct Args
{
    std::string dst_ip   = "127.0.0.1";
    int dst_port         = 0;
    int bind_port        = 49153;
    uint16_t dst_epid    = 0;
    size_t payload_bytes = 1484; // per packet, SC16
    double rate          = 1e6; // samples per second
    uint64_t cap_bytes   = 212992; // downstream buffer (from the initial STRS)
    uint64_t cap_pkts    = 0xFFFFFF;
    uint64_t total_bytes = 0; // 0 = continuous
    bool timed           = false;
    uint64_t timestamp   = 0;
    size_t batch         = 1; // packets per sendmmsg()
    std::string file; // SC16 wire-order payload source, looped; empty = zeros
    std::string stats_out;
};

void usage()
{
    std::fprintf(stderr,
        "chdr_gen --dst IP:PORT --dst-epid N --payload-bytes B --rate SPS\n"
        "         [--cap-bytes B] [--cap-pkts N] [--total-bytes B] [--timestamp T]\n"
        "         [--batch N] [--file sc16.bin] [--bind-port 49153] [--stats-out f.json]\n");
}

Args parse(int argc, char** argv)
{
    Args a;
    for (int i = 1; i < argc; i++) {
        std::string k = argv[i];
        auto v        = [&]() -> std::string {
            if (i + 1 >= argc) {
                usage();
                std::exit(2);
            }
            return argv[++i];
        };
        if (k == "--dst") {
            std::string s = v();
            auto c        = s.rfind(':');
            a.dst_ip      = s.substr(0, c);
            a.dst_port    = std::stoi(s.substr(c + 1));
        } else if (k == "--dst-epid") {
            a.dst_epid = static_cast<uint16_t>(std::stoul(v()));
        } else if (k == "--payload-bytes") {
            a.payload_bytes = std::stoul(v());
        } else if (k == "--rate") {
            a.rate = std::stod(v());
        } else if (k == "--cap-bytes") {
            a.cap_bytes = std::stoull(v());
        } else if (k == "--cap-pkts") {
            a.cap_pkts = std::stoull(v());
        } else if (k == "--total-bytes") {
            a.total_bytes = std::stoull(v());
        } else if (k == "--timestamp") {
            a.timed     = true;
            a.timestamp = std::stoull(v());
        } else if (k == "--batch") {
            a.batch = std::max<size_t>(1, std::stoul(v()));
        } else if (k == "--file") {
            a.file = v();
        } else if (k == "--bind-port") {
            a.bind_port = std::stoi(v());
        } else if (k == "--stats-out") {
            a.stats_out = v();
        } else {
            usage();
            std::exit(2);
        }
    }
    if (a.dst_port == 0 || a.payload_bytes == 0 || a.payload_bytes % 4 || a.rate <= 0) {
        usage();
        std::exit(2);
    }
    return a;
}

// Payload source: the file (or zeros) with the first payload_bytes appended,
// so any offset in [0, len) yields payload_bytes contiguous bytes.
struct Source
{
    std::vector<uint8_t> buf;
    size_t len = 0, pos = 0;

    Source(const std::string& path, size_t payload_bytes)
    {
        if (path.empty()) {
            buf.assign(payload_bytes * 2, 0);
            len = payload_bytes;
        } else {
            std::ifstream f(path, std::ios::binary);
            buf.assign(std::istreambuf_iterator<char>(f), {});
            len = buf.size() & ~size_t(3);
            if (len == 0) {
                std::fprintf(stderr, "chdr_gen: empty source file %s\n", path.c_str());
                std::exit(1);
            }
            buf.resize(len);
            for (size_t i = 0; i < payload_bytes; i++)
                buf.push_back(buf[i % len]);
        }
    }
    const uint8_t* next(size_t n)
    {
        const uint8_t* p = buf.data() + pos;
        pos              = (pos + n) % len;
        return p;
    }
};

struct Stats
{
    uint64_t pkts = 0, bytes = 0, samples = 0, strs = 0, send_calls = 0, eagain = 0;
    double t_sleep = 0, t_fc = 0, t_send = 0, t_build = 0, wall = 0;
};

} // namespace

int main(int argc, char** argv)
{
    Args a = parse(argc, argv);
    std::signal(SIGTERM, on_signal);
    std::signal(SIGINT, on_signal);

    int fd  = socket(AF_INET, SOCK_DGRAM, 0);
    int one = 1;
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
    setsockopt(fd, SOL_SOCKET, SO_REUSEPORT, &one, sizeof(one));
    int sndbuf = 4 << 20;
    setsockopt(fd, SOL_SOCKET, SO_SNDBUF, &sndbuf, sizeof(sndbuf));
    sockaddr_in me{};
    me.sin_family      = AF_INET;
    me.sin_port        = htons(a.bind_port);
    me.sin_addr.s_addr = htonl(INADDR_ANY);
    if (bind(fd, reinterpret_cast<sockaddr*>(&me), sizeof(me)) < 0) {
        std::perror("chdr_gen: bind (is SO_REUSEPORT set on the simulator socket?)");
        return 1;
    }
    sockaddr_in peer{};
    peer.sin_family = AF_INET;
    peer.sin_port   = htons(a.dst_port);
    inet_pton(AF_INET, a.dst_ip.c_str(), &peer.sin_addr);
    if (connect(fd, reinterpret_cast<sockaddr*>(&peer), sizeof(peer)) < 0) {
        std::perror("chdr_gen: connect");
        return 1;
    }

    Source src(a.file, a.payload_bytes);
    const size_t B = a.batch;
    std::vector<uint64_t> hdr(2 * B); // header [+ timestamp] per packet
    std::vector<iovec> iov(3 * B); // header, payload, padding per packet
    static uint8_t zeros[8] = {};
    std::vector<mmsghdr> msgs(B);
    std::vector<size_t> pkt_len(B), pkt_payload(B);

    Stats st;
    uint64_t recv_pkts = 0, recv_bytes = 0; // from STRS (cumulative)
    uint64_t bytes_left = a.total_bytes;
    uint16_t seq        = 0;
    bool first          = true;
    alignas(8) uint8_t rx[256];
    const bool debug = std::getenv("GS_GEN_DEBUG") != nullptr;

    auto drain_strs = [&](int timeout_ms) {
        // Apply every STRS that has arrived; optionally wait for one.
        bool waited = false;
        while (true) {
            int flags = MSG_DONTWAIT;
            if (timeout_ms > 0 && !waited) {
                pollfd p{fd, POLLIN, 0};
                if (poll(&p, 1, timeout_ms) <= 0)
                    return;
                waited = true;
            }
            ssize_t n = recv(fd, rx, sizeof(rx), flags);
            if (n < 16)
                return;
            chdr::chdr_header h(reinterpret_cast<const uint64_t*>(rx)[0]);
            if (h.get_pkt_type() != chdr::PKT_TYPE_STRS)
                continue;
            chdr::strs_payload s;
            s.deserialize<uhd::ENDIANNESS_LITTLE>(
                reinterpret_cast<const uint64_t*>(rx) + 1, (n - 8) / 8);
            if (s.status != chdr::STRS_OKAY) {
                std::fprintf(stderr, "chdr_gen: STRS status %d\n", int(s.status));
            }
            recv_pkts  = s.xfer_count_pkts;
            recv_bytes = s.xfer_count_bytes;
            st.strs++;
            if (debug && st.strs <= 40) {
                std::fprintf(stderr,
                    "chdr_gen STRS #%llu: xfer %llu pkts / %llu B, cap %u pkts / %llu B, "
                    "sent %llu pkts / %llu B\n",
                    (unsigned long long)st.strs, (unsigned long long)s.xfer_count_pkts,
                    (unsigned long long)s.xfer_count_bytes, s.capacity_pkts,
                    (unsigned long long)s.capacity_bytes, (unsigned long long)st.pkts,
                    (unsigned long long)st.bytes);
            }
        }
    };

    const double t0 = now_s();
    double next_send = t0;
    double samples_sent_d = 0;

    while (!g_stop && (a.total_bytes == 0 || bytes_left > 0)) {
        // ---- build a batch of packets ----
        double tb = now_s();
        size_t n  = 0, batch_bytes = 0, batch_samples = 0;
        for (; n < B && (a.total_bytes == 0 || bytes_left > 0); n++) {
            size_t pl = a.payload_bytes;
            if (a.total_bytes) {
                pl = std::min<uint64_t>(pl, bytes_left);
                bytes_left -= pl;
            }
            const bool with_ts = first && a.timed;
            chdr::chdr_header h;
            h.set_pkt_type(with_ts ? chdr::PKT_TYPE_DATA_WITH_TS : chdr::PKT_TYPE_DATA_NO_TS);
            h.set_seq_num(seq++);
            h.set_dst_epid(a.dst_epid);
            h.set_eob(a.total_bytes && bytes_left == 0);
            size_t hdr_bytes = with_ts ? 16 : 8;
            // Length field = header + payload; on the wire the packet is padded
            // to a whole CHDR word (8 B), and UHD's flow-control counts use the
            // padded size (1484 B payload -> 1492 B -> 1496 B on the wire).
            h.set_length(static_cast<uint16_t>(hdr_bytes + pl));
            const size_t pad = (8 - (hdr_bytes + pl) % 8) % 8;
            hdr[2 * n]     = h.pack(); // x86 is little-endian, as is the wire
            hdr[2 * n + 1] = a.timestamp;
            iov[3 * n]     = {&hdr[2 * n], hdr_bytes};
            iov[3 * n + 1] = {const_cast<uint8_t*>(src.next(pl)), pl};
            iov[3 * n + 2] = {zeros, pad};
            msgs[n].msg_hdr = {};
            msgs[n].msg_hdr.msg_iov    = &iov[3 * n];
            msgs[n].msg_hdr.msg_iovlen = pad ? 3 : 2;
            pkt_len[n]     = hdr_bytes + pl + pad;
            pkt_payload[n] = pl;
            batch_bytes += pkt_len[n];
            batch_samples += pl / 4;
            first = false;
        }
        st.t_build += now_s() - tb;

        // ---- pace: release the batch when its first sample is due ----
        double ts = now_s();
        if (next_send > ts)
            sleep_until(next_send);
        st.t_sleep += now_s() - ts;
        samples_sent_d += batch_samples;
        next_send = t0 + samples_sent_d / a.rate;

        // ---- flow control: wait until the downstream buffer has room ----
        double tf = now_s();
        drain_strs(0);
        // In-flight = sent - acknowledged. Signed: if the receiver's count ever
        // runs ahead of ours, that must mean "room", never wrap to "full".
        auto in_flight_bytes = [&]() {
            return int64_t(st.bytes + batch_bytes) - int64_t(recv_bytes);
        };
        auto in_flight_pkts = [&]() { return int64_t(st.pkts + n) - int64_t(recv_pkts); };
        while (!g_stop
               && (in_flight_bytes() > int64_t(a.cap_bytes)
                   || in_flight_pkts() > int64_t(a.cap_pkts))) {
            if (debug) {
                static int blocked_prints = 0;
                if (blocked_prints++ < 10)
                    std::fprintf(stderr,
                        "chdr_gen blocked: sent %llu pkts / %llu B, acked %llu pkts / %llu B, "
                        "cap %llu B\n",
                        (unsigned long long)st.pkts, (unsigned long long)st.bytes,
                        (unsigned long long)recv_pkts, (unsigned long long)recv_bytes,
                        (unsigned long long)a.cap_bytes);
            }
            drain_strs(100);
        }
        st.t_fc += now_s() - tf;

        // ---- send ----
        double tsend = now_s();
        size_t done  = 0;
        while (done < n && !g_stop) {
            int r = sendmmsg(fd, msgs.data() + done, n - done, 0);
            st.send_calls++;
            if (r < 0) {
                if (errno == EAGAIN || errno == ENOBUFS) {
                    st.eagain++;
                    continue;
                }
                if (errno == ECONNREFUSED) { // UHD closed its socket: stream is over
                    g_stop = true;
                    break;
                }
                std::perror("chdr_gen: sendmmsg");
                return 1;
            }
            done += r;
        }
        st.t_send += now_s() - tsend;
        for (size_t i = 0; i < done; i++) {
            st.pkts++;
            st.bytes += pkt_len[i];
            st.samples += pkt_payload[i] / 4;
        }
    }
    st.wall = now_s() - t0;

    char json[768];
    const double np = st.pkts ? double(st.pkts) : 1.0;
    std::snprintf(json, sizeof(json),
        "{\"packets\": %llu, \"bytes\": %llu, \"samples\": %llu, \"wall_s\": %.3f, "
        "\"achieved_sps\": %.0f, \"strs\": %llu, \"send_calls\": %llu, \"eagain\": %llu, "
        "\"batch\": %zu, \"us_per_pkt\": {\"build\": %.3f, \"sleep\": %.3f, \"fc_wait\": %.3f, "
        "\"send\": %.3f}}",
        (unsigned long long)st.pkts, (unsigned long long)st.bytes,
        (unsigned long long)st.samples, st.wall, st.samples / std::max(st.wall, 1e-9),
        (unsigned long long)st.strs, (unsigned long long)st.send_calls,
        (unsigned long long)st.eagain, B, st.t_build / np * 1e6, st.t_sleep / np * 1e6,
        st.t_fc / np * 1e6, st.t_send / np * 1e6);
    std::fprintf(stderr, "chdr_gen stats: %s\n", json);
    if (!a.stats_out.empty()) {
        std::ofstream(a.stats_out) << json << "\n";
    }
    close(fd);
    return 0;
}
