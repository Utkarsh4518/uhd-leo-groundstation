#!/usr/bin/env python3
"""Print the RX streamer's samples-per-packet and the transport frame sizes."""
import uhd

usrp = uhd.usrp.MultiUSRP("type=e3xx,addr=127.0.0.1")
usrp.set_rx_rate(1e6, 0)
st = uhd.usrp.StreamArgs("fc32", "sc16")
st.channels = [0]
rx = usrp.get_rx_stream(st)
print("max_num_samps (spp) =", rx.get_max_num_samps())
tree = usrp.get_tree()
for path in ["/blocks/0/Radio#0/spp", "/mboards/0/args"]:
    try:
        print(path, tree.access_str(path).get())
    except Exception as exc:  # property types vary
        print(path, "->", type(exc).__name__)
