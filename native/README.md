# Native CSI runtimes

## Compact receiver

The compact receiver uses the same signed-byte C11 kernel for the Extended Care-Event Study and the ESP32-S3 firmware. It emits 48 binary32 features on a fixed 4 Hz clock, including erased slots and optional occupied-tone masks. The earlier aligned ordered-feature controller and scorer is available for diagnostic replays, while live builds use the compact gated `sp_policy` state. Build/model input selection, serial deadlines, archival trace and RAM accounting are in the deployment document. [Compact deployment](../docs/DEPLOYMENT.md)

## Original TT-BCC receiver

The three deployment translation units are `shiftproof.c`, `esp_csi.c`, and `firmware.c`. The firmware worker processes one complex frame at a time. It retains 84 Goertzel recurrence values, six previous channels, two pairs of envelope statistics, and a 24-label calibration block. Each nonoverlapping 32-packet window produces 20 binary64 features at a nominal 4 Hz. A frozen four-class model fits in 976 bytes. The public class indices are 0 empty, 1 respiration, 2 walking, and 3 fall. The model in `model_4100.h` was fitted to simulated world 4100.

## Acquisition and worker integration

Configure one ESP32-S3 link with LLTF enabled, 20 MHz primary bandwidth, no secondary channel. Register a CSI callback, copy its short-lived driver payload via `sp_from_idf()` in `firmware.h`, and deliver this copy by value to a statically allocated queue. The worker can feed `sp_firmware_packet()` directly. Size the application queue for the capture rate. Record dropped packets. The driver callback, Wi-Fi/RTOS resources, and firmware task stack require target integration. [ESP-IDF ESP32-S3 CSI guide](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-guides/wifi-driver/wifi-vendor-features.html#wi-fi-channel-state-information)

For serial replay the bounded parser reads the 25-field S3 `CSI_DATA` row with `len,first_word,data` as the final fields. The value before `len` may be named `rx_state` or `rx_format` depending on logger version. The CSV decoder validates the entire declared array and keeps its first 128 values. Host CSV accepts signed 16-bit values because the official logger can apply gain compensation to the driver's signed 8-bit samples. LLTF must be enabled in the capture configuration. Length alone cannot identify a disabled first LTF. [Espressif receiver source](https://github.com/espressif/esp-csi/blob/master/examples/get-started/csi_recv_router/main/app_main.c)

The physical decoder admits LLTF in its 128-byte form or as the first field of compatible 256/384-byte HT payloads. It maps the 64 wire bins ordered 0…31, −32…−1 to the 52 active signed tones ordered −26…−1, +1…+26. Payload components are imaginary first, real second. An invalid first word masks bytes 0 through 3, including the +1 tone. Zero tones exclude affected closure triples. A fully missing band holds its previous value within that window. The upstream README fixture is a valid 128-value logger row with 40 MHz metadata and a secondary channel. It parses successfully and the 20 MHz physical decoder declines it. Tests additionally check every active index against an index-coded supported packet. [ESP-IDF CSI layout table](https://docs.espressif.com/projects/esp-idf/en/stable/esp32s3/api-guides/wifi-driver/wifi-vendor-features.html#wi-fi-channel-state-information) · [Upstream example row](https://github.com/espressif/esp-csi/blob/master/examples/get-started/README.md#csi-data-format)

Initialize once per deployment session. The worker accepts only the configured transmitter and channel. It ignores packets less than 225 ms after the last accepted packet. A gap over 275 ms discards the partial feature window and starts a fresh one. This integration tolerance is a firmware choice. The numerical reference assumes uniform 4 Hz acquisition. The 32-bit timestamp comparison supports rollover for successive packets less than half the counter range apart. Restart clock tracking after a prolonged outage.

A fixed-grid worker can instead match each 250 ms timer tick to at most one packet from the selected link. Call `sp_packet_frame()` on a valid matched packet, fill the frame with complex zero when the slot is empty, and call `sp_push()` exactly once on every tick. This reproduces the simulation’s explicit missing-frame policy. Keep the zero ticks in the 32-position window. Use either the fixed-grid path or the convenience gap-reset path for the full stream.

```c
#include "firmware.h"
#include "model_4100.h"

static sp_firmware worker;

/* Call once, with the actual transmitter address and channel. */
int start_worker(const uint8_t mac[6], unsigned channel)
{
    return sp_firmware_init(&worker, &sp_demo_model, mac, channel);
}

/* Serial path: buffer one complete row (up to 4608 bytes in the measurement).
 * Return 1 only when a complete fresh feature vector is available. */
int ingest_row(const char *row, size_t len)
{
    if (sp_parse_csv(row, len, &worker.packet) != SP_PARSE_OK) return 0;
    return sp_firmware_packet(&worker, &worker.packet) == 1;
}

/* Call exactly once for the new window, before ingesting another one.
 * During SP_AUDITING obtain the human label for this window (or SP_UNKNOWN
 * for an out-of-taxonomy label). Outside SP_AUDITING this argument is ignored. */
sp_label finish_window(int audited_label, unsigned *set_mask)
{
    return sp_observe(&worker.session, &sp_demo_model,
                      worker.features, audited_label, set_mask);
}
```

`SP_PENDING` covers the first five unlabeled pilot windows and all requested audit windows. Three pilot alarms trigger a complete fresh block of 24 consecutively sampled, manually labeled windows. Known-only audits replace the two quantiles at ranks 23 and 24. Any unknown label locks the session after the full audit. Evaluation returns class indices for accepted singletons, `SP_ABSTAIN` for empty/multiple sets, and `SP_SHIFT` for a shift alarm or locked session. Asking for a new label only after an alarming individual audit window would change the sampling law. The initialized session can spend its budget only once.

## Host reproduction

From the project root, with NumPy available, run `python3 scripts/measure_native.py`. This verifies the checked-in model header byte for byte against `results/model.json`. Pass `--write-model` after changing the training export to regenerate the header. The script compiles each runtime object as ISO C11 with warnings as errors. The ESP-IDF shim is guarded by `ESP_PLATFORM`. The host harness uses platform allocator statistics and a monotonic clock. The separate Xtensa build below checks the target ABI. An on-board trace remains necessary to measure physical timing and whole-firmware memory.

The object report lists code, read-only constants, and mutable data separately. Caller-owned state includes one decoded packet, the complex frame, feature output, window state, and controller. The working-byte total adds the complete model even if stored in flash, a 4608-byte serial buffer, and the sum of all compiler-reported runtime stack frames. The runtime functions do not recurse. This accounts for the three deployment objects on the measured ABI. External library call frames, Wi-Fi/RTOS, a user-supplied queue, and benchmark fixtures are outside this total.

The heap probe brackets both timing loops after warm-up. A zero net delta and no allocator imports are reported independently. The kernel timer includes feature extraction and gate computation. The serial timer also includes CSV decoding, signed-tone mapping, and cadence checks. Timing percentiles summarize per-window batch means over 101 batches of 24 windows. A 32-packet observation still takes about eight seconds to acquire.

## ESP32-S3 cross compilation

Activate an ESP-IDF checkout using its export script. Run `python3 scripts/cross_compile_esp32s3.py` from the project root. This configures a temporary ESP32-S3 project, compiles the three strict-C11 objects with the Xtensa toolchain, and compiles a callback using the actual SDK definition of `wifi_csi_info_t`. To reuse an existing ESP32-S3 CMake project containing `main/main.c`, pass `--idf-build path/to/build`. The committed results use ESP-IDF v5.4.4 and GCC 14.2.0.

The cross-compiled core contains 9,574 bytes of .text, 198 bytes of literals/read-only constants and zero bytes of mutable globals. The separately compiled SDK callback adapter occupies 154 instruction bytes. The caller-owned worker needs 2,472 bytes and the model 976. Charging both to RAM, plus the 4,608-byte serial buffer and the sum of the compiler's 1,536 bytes of runtime stack frames, gives 9,592 bytes. The Xtensa objects reference software binary64 arithmetic, math, and memory helpers resolved at link time. Their linked code, stacks and driver resources require whole-application measurement. The core objects import no allocator symbols.
