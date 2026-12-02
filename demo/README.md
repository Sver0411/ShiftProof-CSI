# ShiftProof-CSI Live ESP32-S3 Web Dashboard & Room Calibration Demo

Interactive two-board **ESP32-S3** hardware demo for **ShiftProof-CSI** featuring:
- **Zero-dependency bilingual web dashboard (`EN | 中文`, English default)** with 4 Hz Server-Sent Events (SSE) streaming
- **Live HTML5 Canvas charts** for RF-sanitized motion energy (`||z_t - z_{t-1}||^2`) and dual half-band power tilts (`Tilt Lower / Upper`)
- **Guided 1–2 minute room calibration wizard** (`empty`, `breathing`, `walking`, `fall`) that fits both a fast 0.5 s rolling classifier and a full 48-dimensional ShiftProof-CSI room model, persisting `room_profile.json` and exporting `room_model_export.h`
- **Live on-chip telemetry** confirming real ESP32-S3 Xtensa compute latency (µs) and `0 / 0` runtime heap allocations

> **Scope note:** This `demo/` folder is an interactive hardware demonstration and local room-calibration companion. It does not alter the sealed multi-room evaluation ledgers or archived firmware evidence in [docs/RESULTS.md](../docs/RESULTS.md) and [docs/DEPLOYMENT.md](../docs/DEPLOYMENT.md).

## Hardware Setup

You need **two ESP32-S3 boards** connected via USB data cables (native USB-Serial/JTAG):
1. **TX Board (`tx_beacon/`):** Broadcasts 20 MHz `HT20 MCS0` ESP-NOW frames on Channel 6 at 8 Hz using MAC `02:00:00:00:00:01`. Once flashed, you can power it from any USB wall adapter or power bank **1.5–4 m** across the room.
2. **RX Board (`rx_shiftproof_usb/`):** Runs ShiftProof-CSI's canonical ISO C11 DSP & inference core on the ESP32-S3 and streams 4 Hz slot features (`SP_SLOT`), 8 s decisions (`SP_DEC`), and full 48-dim feature vectors (`SP_FEAT`) over USB-Serial/JTAG.

## Build, Flash, and Launch

Requires **ESP-IDF v5.4+** and **Python 3.9+** (standard library only for the dashboard — no `pip install` needed).

```sh
# 1. Build and flash the TX beacon (replace port with your TX board's serial port)
python3 demo/build_and_flash.py demo/tx_beacon --port /dev/cu.usbmodem1101

# 2. Build and flash the RX ShiftProof-CSI USB receiver (replace port with your RX board's port)
python3 demo/build_and_flash.py demo/rx_shiftproof_usb --port /dev/cu.usbmodem101

# 3. Launch the bilingual web dashboard (defaults to English; switch EN / 中文 in top-right)
python3 demo/web_dashboard.py --port /dev/cu.usbmodem101 --http-port 8766
```

Open `http://127.0.0.1:8766` in your browser. For a lightweight terminal-only monitor, run:

```sh
python3 demo/monitor.py --port /dev/cu.usbmodem101
```
