#!/usr/bin/env python3
"""Where does UHD's receive thread spend its time? Reads stacks.folded files
written by flamegraph.py and reports, for the benchmark's RX thread, the share
of samples under each stage (a sample counts once per stage it passes through).

  rx_breakdown.py results/week5/b1_stock_r1 results/week5/b8_stock_r1 ...
"""
import sys

STAGES = [
    ("any syscall", ("entry_SYSCALL_64",)),
    ("recv()", ("__libc_recv",)),
    ("poll() wait", ("__GI___poll", "do_sys_poll")),
    ("copy to user (copyout)", ("copyout",)),
    ("UDP/socket kernel code", ("udp_recvmsg", "__skb_recv_udp", "skb_copy_datagram")),
    ("sc16->fc32 convert", ("convert_sc16",)),
    ("CHDR header parse", ("chdr_packet_impl",)),
    ("send() flow-ctrl status", ("__libc_send", "__sys_sendto")),
]
THREAD = "bmark_rx_stream"

print(f"{'run':16} {'samples':>8} " + " ".join(f"{s[0]:>22}" for s in STAGES))
for d in sys.argv[1:]:
    tot = 0
    hits = [0] * len(STAGES)
    for line in open(f"{d}/stacks.folded"):
        stack, n = line.rsplit(" ", 1)
        if not stack.startswith(THREAD):
            continue
        n = int(n)
        tot += n
        for i, (_, keys) in enumerate(STAGES):
            if any(k in stack for k in keys):
                hits[i] += n
    name = d.rstrip("/").rsplit("/", 1)[-1]
    print(f"{name:16} {tot:>8} " + " ".join(f"{100 * h / max(tot, 1):>21.1f}%" for h in hits))
