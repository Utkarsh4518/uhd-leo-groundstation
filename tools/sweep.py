#!/usr/bin/env python3
"""Week 3 measurement harness: sweep UHD receive parameters against the MPM
simulator and record throughput, losses and CPU.

For every combination of the swept values it
  1. starts a fresh simulator (scripts/run_sim.sh, null samples),
  2. runs benchmark_rate (RX only) with the device args under test,
  3. samples CPU of the simulator, of benchmark_rate and of every core,
  4. kills the simulator and appends one row to a CSV.

  sweep.py --rates 1e6,2e6,4e6 --frame-sizes 1472,8000 --duration 10 --out results/week3/rate.csv

Throughput is what benchmark_rate actually received divided by the test time:
when the *simulator* cannot produce samples fast enough, UHD sees no error
at all (nothing was lost on the host), the stream just arrives slower than
asked. So "achieved / requested" is the key column, next to dropped
samples, overruns and sequence errors (losses on the host side).
"""
import argparse
import csv
import itertools
import os
import re
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

GS = Path.home() / "groundstation"
PREFIX = GS / "prefix"
BENCH = PREFIX / "lib/uhd/examples/benchmark_rate"
CLK_TCK = os.sysconf("SC_CLK_TCK")
NCPU = os.cpu_count()


def env():
    e = dict(os.environ)
    e["PATH"] = f"{PREFIX}/bin:" + e.get("PATH", "")
    e["LD_LIBRARY_PATH"] = f"{PREFIX}/lib:" + e.get("LD_LIBRARY_PATH", "")
    py = f"python{sys.version_info.major}.{sys.version_info.minor}"
    e["PYTHONPATH"] = f"{PREFIX}/lib/{py}/site-packages:" + e.get("PYTHONPATH", "")
    return e


def proc_ticks(pid):
    """utime+stime of a process including its threads (not children)."""
    try:
        f = open(f"/proc/{pid}/stat").read()
        fields = f[f.rfind(")") + 2 :].split()
        return int(fields[11]) + int(fields[12])
    except (FileNotFoundError, ProcessLookupError, IndexError):
        return None  # exited: keep the last value we saw


def descendants(pid):
    """All descendant pids. Each thread has its own children list, and
    multiprocessing may fork from a non-main thread, so read every task."""
    out = []
    try:
        tids = os.listdir(f"/proc/{pid}/task")
    except FileNotFoundError:
        return out
    for tid in tids:
        try:
            kids = open(f"/proc/{pid}/task/{tid}/children").read().split()
        except FileNotFoundError:
            continue
        for k in kids:
            out.append(int(k))
            out.extend(descendants(int(k)))
    return out


def cpu_times():
    """Per-core (busy, total) jiffies from /proc/stat."""
    res = []
    for line in open("/proc/stat"):
        if re.match(r"cpu\d+ ", line):
            v = list(map(int, line.split()[1:]))
            idle = v[3] + v[4]
            res.append((sum(v) - idle, sum(v)))
    return res


class CpuSampler(threading.Thread):
    """Integrates CPU use of process trees and per-core load while running."""

    def __init__(self, roots):
        super().__init__(daemon=True)
        self.roots = roots  # name -> root pid (callable returning pid)
        self.stop_ev = threading.Event()
        self.ticks = {k: {} for k in roots}  # name -> {pid: (first, last)}
        self.thread_ticks = {k: {} for k in roots}  # name -> {(pid, tid): (first, last)}
        self.t0 = self.t1 = None
        self.c0 = self.c1 = None

    def snap(self):
        for name, getpid in self.roots.items():
            root = getpid()
            if not root:
                continue
            for pid in [root] + descendants(root):
                t = proc_ticks(pid)
                if t is None:
                    continue
                first, _ = self.ticks[name].get(pid, (t, t))
                self.ticks[name][pid] = (first, t)
                try:
                    tids = os.listdir(f"/proc/{pid}/task")
                except FileNotFoundError:
                    continue
                for tid in tids:
                    tt = proc_ticks(f"{pid}/task/{tid}")
                    if tt is None:
                        continue
                    key = (pid, tid)
                    first, _ = self.thread_ticks[name].get(key, (tt, tt))
                    self.thread_ticks[name][key] = (first, tt)

    def run(self):
        self.t0, self.c0 = time.monotonic(), cpu_times()
        self.snap()  # baseline at stream start
        while not self.stop_ev.wait(0.2):
            self.snap()
        self.snap()
        self.t1, self.c1 = time.monotonic(), cpu_times()

    def result(self):
        wall = self.t1 - self.t0
        out = {}
        for name, d in self.ticks.items():
            used = sum(last - first for first, last in d.values()) / CLK_TCK
            out[f"cpu_{name}_pct"] = round(100 * used / wall, 1)  # 100 = one core
            busiest = max((last - first for first, last in self.thread_ticks[name].values()), default=0)
            out[f"cpu_{name}_top_thread_pct"] = round(100 * busiest / CLK_TCK / wall, 1)
        loads = [100 * (b1 - b0) / max(1, t1 - t0) for (b0, t0), (b1, t1) in zip(self.c0, self.c1)]
        out["core_max_pct"] = round(max(loads), 1)
        out["cores_busy_sum_pct"] = round(sum(loads), 1)
        return out


SUMMARY = {
    "rx_samples": r"Num received samples:\s+(\d+)",
    "rx_dropped": r"Num dropped samples:\s+(\d+)",
    "rx_overruns": r"Num overruns detected:\s+(\d+)",
    "rx_seq_errors": r"Num sequence errors \(Rx\):\s+(\d+)",
    "rx_timeouts": r"Num timeouts \(Rx\):\s+(\d+)",
}


def start_sim(config, log_path, send_path="queue", gen_batch=1):
    """send_path: queue (stock Python), direct (Python, no hand-off) or
    cpp (data plane in gen/chdr_gen, launched by the simulator per stream)."""
    log = open(log_path, "w")
    e = env()
    e["GS_SIM_DIRECT_SEND"] = "1" if send_path == "direct" else "0"
    e["GS_SIM_DATA_PLANE"] = "cpp" if send_path == "cpp" else "python"
    e["GS_GEN_BATCH"] = str(gen_batch)
    p = subprocess.Popen(["bash", str(GS / "scripts/run_sim.sh"), config], stdout=log,
                         stderr=subprocess.STDOUT, env=e, start_new_session=True)
    for _ in range(60):
        time.sleep(0.5)
        if "RPC server ready" in open(log_path).read():
            return p
    raise RuntimeError(f"simulator did not start, see {log_path}")


def stop_sim(p):
    try:
        os.killpg(p.pid, signal.SIGINT)
        p.wait(timeout=5)
    except Exception:
        os.killpg(p.pid, signal.SIGKILL)
    subprocess.run(["pkill", "-f", "[u]srp_hwd.py"], check=False)
    time.sleep(1)


def sim_pid():
    r = subprocess.run(["pgrep", "-of", "[u]srp_hwd.py"], capture_output=True, text=True)
    return int(r.stdout.split()[0]) if r.stdout.strip() else None


def run_one(cfg, a, logdir, idx):
    dev_args = "type=e3xx,addr=127.0.0.1"
    for k in ("recv_frame_size", "num_recv_frames", "recv_buff_size"):
        if cfg.get(k):
            dev_args += f",{k}={cfg[k]}"
    sim = start_sim(a.sim_config, logdir / f"{idx:03d}_sim.log", cfg["send_path"], cfg.get("gen_batch", 1))
    bench_log = logdir / f"{idx:03d}_bench.log"
    cmd = ["stdbuf", "-oL", "-eL", str(BENCH), "--args", dev_args, "--rx_rate", str(cfg["rate"]),
           "--duration", str(a.duration), "--channels", "0", "--rx_cpu", a.rx_cpu]
    holder = {}
    sampler = CpuSampler({"sim": sim_pid, "bench": lambda: holder.get("pid")})
    with open(bench_log, "w") as lf:
        bp = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, env=env())
        holder["pid"] = bp.pid
        # sample only while streaming: benchmark_rate prints this when RX starts
        for _ in range(600):
            if "Testing receive rate" in open(bench_log).read() or bp.poll() is not None:
                break
            time.sleep(0.05)
        sampler.start()
        try:
            bp.wait(timeout=a.duration + 120)
        except subprocess.TimeoutExpired:
            bp.kill()
        sampler.stop_ev.set()
        sampler.join()
    stop_sim(sim)
    text = open(bench_log).read()
    row = dict(cfg)
    for k, rx in SUMMARY.items():
        m = re.search(rx, text)
        row[k] = int(m.group(1)) if m else None
    sim_log = open(logdir / f"{idx:03d}_sim.log").read()
    m = re.search(r"packet_samples: (\d+)", sim_log)
    row["payload_bytes"] = int(m.group(1)) if m else None
    m = re.search(r"Downstream Buffer Capacity: \d+ packets or (\d+) bytes", sim_log)
    row["fc_window_bytes"] = int(m.group(1)) if m else None
    # C++ generator stats (printed on exit), see gen/chdr_gen.cpp
    m = re.search(r"chdr_gen stats: (\{.*\})", sim_log)
    if m:
        import json
        g = json.loads(m.group(1))
        row["gen_achieved_sps"] = round(g["achieved_sps"])
        row["gen_strs"] = g["strs"]
        row["gen_eagain"] = g["eagain"]
        for k, v in g["us_per_pkt"].items():
            row[f"gen_{k}_us"] = v
    m = re.search(r"Data plane: launching (\S+)", sim_log)
    row["data_plane"] = "cpp" if m else "python"
    # simulator packet-loop stage timers (us per packet), see chdr_stream.py
    m = re.search(r"Stage times: (.*?) \|", re.sub(r"\x1b\[[0-9;]*m", "", sim_log))
    if m:
        for name, us in re.findall(r"(\w+) [\d.]+% \(([\d.]+) us/pkt\)", m.group(1)):
            row[f"sim_{name}_us"] = float(us)
    row["achieved_sps"] = round(row["rx_samples"] / a.duration) if row["rx_samples"] else 0
    row["achieved_ratio"] = round(row["achieved_sps"] / cfg["rate"], 3)
    row["sock_buff_warn"] = "could not be resized" in text
    row["error"] = "ERROR" in text and row["rx_samples"] in (None, 0)
    row.update(sampler.result())
    return row


def floats(s):
    return [float(x) for x in s.split(",")] if s else [None]


def ints(s):
    return [int(float(x)) for x in s.split(",")] if s else [None]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--rates", type=floats, default=[1e6])
    p.add_argument("--frame-sizes", type=ints, default=[None], help="recv_frame_size (bytes)")
    p.add_argument("--num-frames", type=ints, default=[None], help="num_recv_frames")
    p.add_argument("--buff-sizes", type=ints, default=[None], help="recv_buff_size (bytes)")
    p.add_argument("--duration", type=float, default=10)
    p.add_argument("--repeats", type=int, default=1)
    p.add_argument("--rx-cpu", default="fc32", help="host sample type (fc32 or sc16)")
    p.add_argument("--sim-config", default=str(GS / "config/sim_e320.ini"))
    p.add_argument("--send-paths", default="queue",
                   help="data plane(s): queue (stock Python: hand-off to socket thread), "
                        "direct (Python, no hand-off), cpp (gen/chdr_gen)")
    p.add_argument("--gen-batches", type=ints, default=[1], help="cpp only: packets per sendmmsg()")
    p.add_argument("--out", required=True)
    a = p.parse_args()

    out = Path(a.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    logdir = out.with_suffix("")
    logdir.mkdir(parents=True, exist_ok=True)
    grid = list(itertools.product(a.send_paths.split(","), a.gen_batches, a.rates, a.frame_sizes,
                                  a.num_frames, a.buff_sizes, range(a.repeats)))
    grid = [g for g in grid if g[0] == "cpp" or g[1] == a.gen_batches[0]]  # batch only varies for cpp
    print(f"{len(grid)} runs x ~{a.duration + 8:.0f} s", flush=True)
    writer = None
    with open(out, "w", newline="") as f:
        for idx, (sp, gb, rate, fs, nf, bs, rep) in enumerate(grid):
            cfg = {"send_path": sp, "gen_batch": gb, "rate": rate, "recv_frame_size": fs,
                   "num_recv_frames": nf, "recv_buff_size": bs, "repeat": rep, "rx_cpu": a.rx_cpu}
            try:
                row = run_one(cfg, a, logdir, idx)
            except Exception as exc:  # keep sweeping
                row = dict(cfg, error=str(exc))
            if writer is None:
                writer = csv.DictWriter(f, fieldnames=list(row.keys()), extrasaction="ignore")
                writer.writeheader()
            writer.writerow(row)
            f.flush()
            print(f"[{idx + 1}/{len(grid)}] {sp} rate={rate / 1e6:g}M fs={fs} nf={nf} bs={bs} -> "
                  f"{row.get('achieved_sps', 0) / 1e6:.3f} Msps ({row.get('achieved_ratio')}), "
                  f"drop={row.get('rx_dropped')} ovr={row.get('rx_overruns')} seq={row.get('rx_seq_errors')} "
                  f"sim={row.get('cpu_sim_pct')}% bench={row.get('cpu_bench_pct')}% "
                  f"send={row.get('sim_send_us')}us/pkt", flush=True)


if __name__ == "__main__":
    main()
