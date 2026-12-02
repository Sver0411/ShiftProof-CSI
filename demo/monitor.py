#!/usr/bin/env python3
"""Real-time terminal dashboard for ShiftProof-CSI on ESP32-S3 over USB Serial/JTAG."""
import argparse
import math
import os
import select
import sys
import termios
import time

LABELS = {
    -2: "UNAVAILABLE (信号不足/不可用)",
    -1: "WITHHOLD (安全拒识)",
    0: "EMPTY (空房)",
    1: "BREATHING (静坐呼吸)",
    2: "WALKING (行走)",
    3: "FALL (跌倒)",
}


def open_serial(port: str, baud: int = 115200) -> int:
    fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    attrs = termios.tcgetattr(fd)
    attrs[0] = 0
    attrs[1] = 0
    attrs[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
    attrs[3] = 0
    attrs[4] = termios.B115200
    attrs[5] = termios.B115200
    attrs[6][termios.VMIN] = 0
    attrs[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSANOW, attrs)
    return fd


def bar(val: float, max_val: float, width: int = 32) -> str:
    ratio = max(0.0, min(1.0, val / max_val if max_val > 0 else 0.0))
    filled = int(round(ratio * width))
    return "█" * filled + "░" * (width - filled)


def motion_level(inc: float) -> str:
    if inc < 0.0004:
        return "STILL / BREATHING"
    if inc < 0.004:
        return "MICRO-MOTION"
    if inc < 0.03:
        return "MOVING / WALK"
    return "STRONG IMPULSE!"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", default="/dev/cu.usbmodem101", help="RX ESP32-S3 serial port")
    ap.add_argument("--duration", type=float, default=0.0, help="Stop after N seconds (0=forever)")
    ap.add_argument("--log", default="", help="Optional path to append raw serial lines")
    args = ap.parse_args()

    fd = open_serial(args.port)
    logf = open(args.log, "a", encoding="utf-8") if args.log else None
    buf = b""
    t_start = time.time()
    last_dec = None
    slot_count = 0
    history = []

    print(f"\n=== ShiftProof-CSI Live ESP32-S3 Monitor ({args.port}) ===")
    print("Waiting for live 4 Hz RF-sanitized CSI stream from RX board...\n", flush=True)

    try:
        while True:
            if args.duration > 0 and (time.time() - t_start) >= args.duration:
                break
            r, _, _ = select.select([fd], [], [], 0.25)
            if not r:
                continue
            try:
                chunk = os.read(fd, 4096)
            except BlockingIOError:
                continue
            if not chunk:
                continue
            buf += chunk
            while b"\n" in buf:
                raw_line, buf = buf.split(b"\n", 1)
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                if logf:
                    logf.write(f"{time.time():.3f},{line}\n")
                    logf.flush()
                if line.startswith("SP_RX_READY") or line.startswith("SP_DIAG"):
                    print(f"[INFO] {line}", flush=True)
                elif line.startswith("SP_SLOT,"):
                    parts = line.split(",")
                    if len(parts) < 13:
                        continue
                    slot = int(parts[1])
                    present = int(parts[2])
                    rssi = int(parts[3])
                    valid = int(parts[4])
                    inc = float(parts[5])
                    tilt0 = float(parts[6])
                    tilt1 = float(parts[7])
                    acc = int(parts[8])
                    gaps = int(parts[9])
                    filt = int(parts[10])
                    dsp_us = int(parts[11])
                    slot_count += 1
                    # Log-compressed bar for smooth visual sensitivity from 1e-4 to 0.2
                    log_score = max(0.0, math.log10(max(inc, 1e-5)) + 5.0)
                    meter = bar(log_score, 4.3, 28)
                    tag = motion_level(inc) if present and valid else ("NO-PKT" if not present else "INVALID")
                    print(
                        f"slot={slot:4d} | pkt={'OK' if present else '--'} rssi={rssi:4d}dBm | "
                        f"motion={inc:8.5f} [{meter}] {tag:17s} | "
                        f"tilt=({tilt0:+.2f},{tilt1:+.2f}) | dsp={dsp_us:4d}us | acc={acc} gap={gaps}",
                        flush=True,
                    )
                elif line.startswith("SP_DEC,"):
                    parts = line.split(",")
                    if len(parts) < 15:
                        continue
                    epoch = int(parts[1])
                    win = int(parts[2])
                    pub = int(parts[3])
                    prop = int(parts[4])
                    fall_s = float(parts[5])
                    rout_s = float(parts[6])
                    b_cl = float(parts[7])
                    b_ti = float(parts[8])
                    burst = float(parts[9])
                    reasons = int(parts[10])
                    comp_us = int(parts[11])
                    walloc = int(parts[12])
                    calloc = int(parts[13])
                    fheap = int(parts[14])
                    last_dec = (epoch, win, pub, prop, fall_s, comp_us)
                    print(
                        "\n" + "=" * 96 + "\n"
                        f"[8s ON-CHIP C11 INFERENCE] Epoch {epoch} Win {win:2d} | "
                        f"Public: {LABELS.get(pub, str(pub))} | Proposed: {LABELS.get(prop, str(prop))}\n"
                        f"  Fall Score: {fall_s:.4f} | Routine: {rout_s:.4f} | "
                        f"16s Breath(Cl/Ti): {b_cl:.3f}/{b_ti:.3f} | BurstPeak: {burst:.4f} | GateMask: {reasons}\n"
                        f"  ESP32-S3 Real Compute: {comp_us} us | Runtime Heap Allocs (worker/cb): {walloc}/{calloc} | Min Free Heap: {fheap} B\n"
                        + "=" * 96 + "\n",
                        flush=True,
                    )
    except KeyboardInterrupt:
        print("\nStopped by user.")
    finally:
        os.close(fd)
        if logf:
            logf.close()


if __name__ == "__main__":
    main()
