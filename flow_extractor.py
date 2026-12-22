"""Turn a packet capture into flow features like the ones the model was trained on.

IMPORTANT - honest note: this is OUR OWN re-implementation of CICFlowMeter-style features
(the original Java tool could not be run on this project). It follows the same definitions
(durations in microseconds, payload-based packet lengths, 120 s flow timeout, 5 s active/idle
threshold) but it is an APPROXIMATION. Bulk features are set to 0. Treat any ML result that
uses it as EXPERIMENTAL.

Packets are read with tshark (fast), flows are built with pandas/numpy.
"""
import os
import subprocess

import numpy as np
import pandas as pd

FLOW_TIMEOUT = 120.0        # seconds, a flow longer than this is split
ACTIVE_TIMEOUT = 5.0        # seconds, a gap bigger than this starts a new "active" period
SUBFLOW_GAP = 1.0           # seconds, a gap bigger than this starts a new subflow

PACKET_FIELDS = [
    "frame.time_epoch", "ip.src", "ip.dst", "ip.proto", "tcp.srcport", "tcp.dstport",
    "udp.srcport", "udp.dstport", "ip.hdr_len", "tcp.hdr_len", "tcp.len", "udp.length",
    "tcp.flags", "tcp.window_size_value", "eth.src",
]


def read_packets(pcap_path, cache_csv=None):
    """Use tshark to dump the TCP/UDP packets of a capture into a DataFrame."""
    if cache_csv and os.path.exists(cache_csv):
        return pd.read_csv(cache_csv, dtype=str)
    command = ["tshark", "-r", pcap_path, "-Y", "ip and (tcp or udp)", "-T", "fields",
               "-E", "separator=,", "-E", "header=y", "-E", "occurrence=f"]
    for field in PACKET_FIELDS:
        command += ["-e", field]
    out_path = cache_csv or (pcap_path + ".packets.csv")
    with open(out_path, "w", newline="") as handle:
        result = subprocess.run(command, stdout=handle, stderr=subprocess.PIPE, text=True)
    if result.returncode != 0:
        raise RuntimeError("tshark failed: " + result.stderr[-500:])
    return pd.read_csv(out_path, dtype=str)


def _num(series):
    return pd.to_numeric(series, errors="coerce")


def prepare_packets(raw):
    """Clean the raw tshark columns into numeric columns."""
    pk = pd.DataFrame()
    pk["t"] = _num(raw["frame.time_epoch"])
    pk["src"], pk["dst"] = raw["ip.src"], raw["ip.dst"]
    pk["proto"] = _num(raw["ip.proto"])
    pk["sport"] = _num(raw["tcp.srcport"]).fillna(_num(raw["udp.srcport"]))
    pk["dport"] = _num(raw["tcp.dstport"]).fillna(_num(raw["udp.dstport"]))
    is_tcp = pk["proto"] == 6
    pk["payload"] = np.where(is_tcp, _num(raw["tcp.len"]), _num(raw["udp.length"]) - 8).astype(float)
    pk["hdr"] = _num(raw["ip.hdr_len"]).fillna(20) + np.where(is_tcp, _num(raw["tcp.hdr_len"]).fillna(20), 8)
    flags = raw["tcp.flags"].fillna("0x0").map(lambda v: int(v, 16) if isinstance(v, str) and v.startswith("0x") else 0)
    pk["flags"] = np.where(is_tcp, flags, 0)
    pk["win"] = _num(raw["tcp.window_size_value"]).fillna(0)
    pk["mac"] = raw["eth.src"]
    pk = pk.dropna(subset=["t", "src", "dst", "proto", "sport", "dport", "payload"])
    pk = pk[pk["proto"].isin([6, 17]) & (pk["payload"] >= 0)]
    return pk.sort_values("t", kind="stable").reset_index(drop=True)


def _stats(values):
    """mean, std (population), max, min; zeros for an empty list."""
    if len(values) == 0:
        return 0.0, 0.0, 0.0, 0.0
    v = np.asarray(values, dtype=float)
    return float(v.mean()), float(v.std()), float(v.max()), float(v.min())


def _flow_row(t, fwd, payload, hdr, flags, win, sport_fwd, dport_fwd, proto):
    n = len(t)
    duration = (t[-1] - t[0])                      # seconds
    if n < 2 or duration <= 0:
        return None
    us = 1e6
    f, b = fwd, ~fwd
    nf, nb = int(f.sum()), int(b.sum())

    def iat(mask):
        tt = t[mask]
        return np.diff(tt) * us if len(tt) > 1 else np.array([])

    flow_iat, fwd_iat, bwd_iat = iat(np.ones(n, bool)), iat(f), iat(b)
    fl_m, fl_s, fl_x, fl_n = _stats(flow_iat)
    fi_m, fi_s, fi_x, fi_n = _stats(fwd_iat)
    bi_m, bi_s, bi_x, bi_n = _stats(bwd_iat)
    fp_m, fp_s, fp_x, fp_n = _stats(payload[f])
    bp_m, bp_s, bp_x, bp_n = _stats(payload[b])
    pl_m, pl_s, pl_x, pl_n = _stats(payload)
    tot_f, tot_b = float(payload[f].sum()), float(payload[b].sum())

    def fcount(mask, bit):
        return int(((flags[mask] & bit) > 0).sum())

    # active / idle periods
    gaps = np.diff(t)
    big = gaps > ACTIVE_TIMEOUT
    if big.any():
        cuts = np.where(big)[0]
        starts = np.concatenate([[0], cuts + 1])
        ends = np.concatenate([cuts, [n - 1]])
        active = (t[ends] - t[starts]) * us
        idle = gaps[big] * us
    else:
        active, idle = np.array([]), np.array([])
    ac_m, ac_s, ac_x, ac_n = _stats(active)
    id_m, id_s, id_x, id_n = _stats(idle)

    subflows = 1 + int((gaps > SUBFLOW_GAP).sum())
    first_f = np.where(f)[0][0]
    first_b = np.where(b)[0][0] if nb else None

    return {
        "SrcPort": sport_fwd, "DstPort": dport_fwd, "Protocol": proto,
        "FlowDuration": duration * us, "TotFwdPkts": nf, "TotBwdPkts": nb,
        "TotLenFwdPkts": tot_f, "TotLenBwdPkts": tot_b,
        "FwdPktLenMax": fp_x, "FwdPktLenMin": fp_n, "FwdPktLenMean": fp_m, "FwdPktLenStd": fp_s,
        "BwdPktLenMax": bp_x, "BwdPktLenMin": bp_n, "BwdPktLenMean": bp_m, "BwdPktLenStd": bp_s,
        "FlowByts/s": (tot_f + tot_b) / duration, "FlowPkts/s": n / duration,
        "FlowIATMean": fl_m, "FlowIATStd": fl_s, "FlowIATMax": fl_x, "FlowIATMin": fl_n,
        "FwdIATTot": float(fwd_iat.sum()), "FwdIATMean": fi_m, "FwdIATStd": fi_s, "FwdIATMax": fi_x, "FwdIATMin": fi_n,
        "BwdIATTot": float(bwd_iat.sum()), "BwdIATMean": bi_m, "BwdIATStd": bi_s, "BwdIATMax": bi_x, "BwdIATMin": bi_n,
        "FwdPSHFlags": fcount(f, 0x08), "BwdPSHFlags": fcount(b, 0x08),
        "FwdURGFlags": fcount(f, 0x20), "BwdURGFlags": fcount(b, 0x20),
        "FwdHeaderLen": float(hdr[f].sum()), "BwdHeaderLen": float(hdr[b].sum()),
        "FwdPkts/s": nf / duration, "BwdPkts/s": nb / duration,
        "PktLenMin": pl_n, "PktLenMax": pl_x, "PktLenMean": pl_m, "PktLenStd": pl_s, "PktLenVar": pl_s ** 2,
        "FINFlagCnt": fcount(np.ones(n, bool), 0x01), "SYNFlagCnt": fcount(np.ones(n, bool), 0x02),
        "RSTFlagCnt": fcount(np.ones(n, bool), 0x04), "PSHFlagCnt": fcount(np.ones(n, bool), 0x08),
        "ACKFlagCnt": fcount(np.ones(n, bool), 0x10), "URGFlagCnt": fcount(np.ones(n, bool), 0x20),
        "CWEFlagCount": fcount(np.ones(n, bool), 0x80), "ECEFlagCnt": fcount(np.ones(n, bool), 0x40),
        "Down/UpRatio": nb / nf, "PktSizeAvg": pl_m, "FwdSegSizeAvg": fp_m, "BwdSegSizeAvg": bp_m,
        "FwdByts/bAvg": 0, "FwdPkts/bAvg": 0, "FwdBlkRateAvg": 0,
        "BwdByts/bAvg": 0, "BwdPkts/bAvg": 0, "BwdBlkRateAvg": 0,
        "SubflowFwdPkts": nf / subflows, "SubflowFwdByts": tot_f / subflows,
        "SubflowBwdPkts": nb / subflows, "SubflowBwdByts": tot_b / subflows,
        # the training data uses -1 when there is no TCP window (UDP, or no packet in that direction)
        "InitFwdWinByts": float(win[first_f]) if proto == 6 else -1,
        "InitBwdWinByts": float(win[first_b]) if (proto == 6 and first_b is not None) else -1,
        "FwdActDataPkts": int((payload[f] > 0).sum()), "FwdSegSizeMin": float(hdr[f].min()),
        "ActiveMean": ac_m, "ActiveStd": ac_s, "ActiveMax": ac_x, "ActiveMin": ac_n,
        "IdleMean": id_m, "IdleStd": id_s, "IdleMax": id_x, "IdleMin": id_n,
    }


def packets_to_flows(pk):
    """pk: output of prepare_packets. Returns one row per flow (features + client info)."""
    a = pk["src"] + ":" + pk["sport"].astype(int).astype(str)
    b = pk["dst"] + ":" + pk["dport"].astype(int).astype(str)
    key = pk["proto"].astype(int).astype(str) + "|" + np.where(a < b, a + "|" + b, b + "|" + a)
    rows = []
    for _, g in pk.groupby(key, sort=False):
        t = g["t"].values
        src, sport = g["src"].values, g["sport"].values
        # split by flow timeout
        start = 0
        while start < len(t):
            end = start
            while end < len(t) and t[end] - t[start] <= FLOW_TIMEOUT:
                end += 1
            sl = slice(start, end)
            fwd = (src[sl] == src[start]) & (sport[sl] == sport[start])
            row = _flow_row(t[sl], fwd, g["payload"].values[sl], g["hdr"].values[sl],
                            g["flags"].values[sl].astype(int), g["win"].values[sl],
                            int(sport[start]), int(g["dport"].values[start]), int(g["proto"].values[start]))
            if row:
                row["_src_ip"], row["_dst_ip"] = src[start], g["dst"].values[start]
                row["_src_mac"] = g["mac"].values[start]
                row["_start"] = t[start]
                rows.append(row)
            start = end
    return pd.DataFrame(rows)


CHUNK_SECONDS = 60          # live capture is processed one minute at a time; training does the same


def flows_in_chunks(pk, seconds=CHUNK_SECONDS):
    """Cut a long capture into 1-minute pieces before building flows, exactly like the live
    watcher sees the traffic. This keeps training flows and live flows comparable."""
    if pk.empty:
        return pd.DataFrame()
    chunk = ((pk["t"] - pk["t"].min()) // seconds).astype(int)
    parts = [packets_to_flows(part.reset_index(drop=True)) for _, part in pk.groupby(chunk, sort=True)]
    parts = [p for p in parts if not p.empty]
    return pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()


def device_ip_of(src_ip, dst_ip, hotspot_prefix="192.168.137.", gateway="192.168.137.1"):
    """The hotspot client a flow belongs to (or None)."""
    for ip in (src_ip, dst_ip):
        if (isinstance(ip, str) and ip.startswith(hotspot_prefix) and ip != gateway
                and not ip.endswith((".255", ".0"))):      # broadcast / network address, not a device
            return ip
    return None