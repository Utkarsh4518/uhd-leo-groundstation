#!/usr/bin/env python3
"""Decode-success sweeps (week 8): vary one channel parameter, run N noisy
trials per value through emu/chanemu -> gr_satellites, and count only frames
that are byte-identical to the frame decoded from the original recording.

  decode_sweep.py --key ao73 --sat AO-73 --rb 1200 --values 0,2,4,6 \
      --vary "--snr-ref-db {snr}" --trials 6 --out results/week8/ao73_ebn0.csv

Template fields in --vary / --fixed:
  {v}    the swept value
  {snr}  SNR over the full sample rate for Eb/N0 = v: v + 10*log10(rb/fs)
  {snr_ref}  the same for --ebn0-ref (fixed Eb/N0 for non-Eb/N0 sweeps)
  {inr}  chanemu's full-band INR for an in-band INR of v: interference relative
         to the noise in a bandwidth of rb (link-budget convention), i.e.
         v + 10*log10(rb/fs)
Trials use different noise seeds (chanemu --seed). Decodes run in parallel.
"""
import argparse
import csv
import math
import os
import re
import shlex
import subprocess
import tempfile
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor

GS = os.path.expanduser("~/groundstation")
FS = 480_000
HEX = re.compile(r"^[0-9a-f]{4}: ((?:[0-9a-f]{2} ?)+)")


def frames(text):
    """List of frames (hex strings) from gr_satellites --hexdump output."""
    out, cur = [], None
    for line in text.splitlines():
        if "pdu length" in line:
            if cur is not None:
                out.append(cur)
            cur = ""
        elif cur is not None:
            m = HEX.match(line)
            if m:
                cur += m.group(1).replace(" ", "")
            elif line.startswith("****") and cur:
                out.append(cur)
                cur = None
    if cur:
        out.append(cur)
    return out


def one(task):
    key, sat, chan_args, seed = task
    with tempfile.TemporaryDirectory() as d:
        x = os.path.join(d, "x.cf32")
        r = subprocess.run([os.path.join(GS, "prefix/bin/chanemu"), "--in", os.path.join(GS, f"data/iq/{key}.cf32"),
                            "--out", x, "--fs", str(FS), "--seed", str(seed)] + chan_args,
                           capture_output=True, text=True)
        if r.returncode:
            return None, r.stderr[-300:]
        g = subprocess.run(["gr_satellites", sat, "--rawfile", x, "--iq", "--samp_rate", str(FS), "--hexdump"],
                           capture_output=True, text=True, timeout=600)
        return frames(g.stdout + g.stderr), ""


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--key", required=True)
    p.add_argument("--sat", required=True)
    p.add_argument("--rb", type=float, required=True, help="bit rate (for Eb/N0 <-> SNR)")
    p.add_argument("--values", required=True, help="comma list of swept values")
    p.add_argument("--vary", required=True, help="chanemu args template with {v}/{snr}")
    p.add_argument("--fixed", default="", help="chanemu args template applied to every run")
    p.add_argument("--ebn0-ref", type=float, default=None)
    p.add_argument("--trials", type=int, default=6)
    p.add_argument("--workers", type=int, default=8)
    p.add_argument("--out", required=True)
    a = p.parse_args()

    ref = set(frames(open(os.path.join(GS, f"logs/week2/{a.key}_wav.txt")).read()))
    if not ref:
        raise SystemExit("no reference frames; run scripts/week2_file_decode.sh first")
    values = [float(v) for v in a.values.split(",")]
    off = 10 * math.log10(a.rb / FS)
    tasks, meta = [], []
    for v in values:
        fields = {"v": v, "snr": round(v + off, 3),
                  "snr_ref": round(a.ebn0_ref + off, 3) if a.ebn0_ref is not None else "",
                  "inr": round(v + off, 3)}
        args = shlex.split(a.fixed.format(**fields)) + shlex.split(a.vary.format(**fields))
        for t in range(a.trials):
            seed = 1000 + t
            tasks.append((a.key, a.sat, args, seed))
            meta.append((v, t, seed))
    os.makedirs(os.path.dirname(a.out) or ".", exist_ok=True)
    stats = defaultdict(lambda: [0, 0, 0])  # trials, any frame, correct frame
    with ProcessPoolExecutor(a.workers) as ex, open(a.out, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["value", "trial", "seed", "frames", "correct_frames"])
        for (v, t, seed), (fr, err) in zip(meta, ex.map(one, tasks)):
            if fr is None:
                print(f"chanemu failed at {v}: {err}")
                continue
            correct = sum(1 for x in fr if x in ref)
            w.writerow([v, t, seed, len(fr), correct])
            s = stats[v]
            s[0] += 1
            s[1] += int(len(fr) > 0)
            s[2] += int(correct > 0)
    print(f"{a.key}: value -> correct-frame success (any frame)  [{a.trials} trials each]")
    for v in values:
        n, anyf, ok = stats[v]
        print(f"  {v:>9g}: {ok}/{n} ({100 * ok / max(n, 1):.0f}%)  any {anyf}/{n}")


if __name__ == "__main__":
    main()
