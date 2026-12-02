# Comparator implementations

- **Adjacent-Edge Subspace** uses a float32 DSP core and a ctypes interface. The host build omits the serial adapter.
- **Source-Anchored Transport** uses causal diagonal transport and delayed verification. [Controller](transport_c.py)
- **Robust-Triple Pooling** uses disjoint tone triples and a robust location estimate. [Reference implementation](robust_d.py)
- **TT-BCC** uses the original spectral features and a pilot-triggered block of labels. [Controller](../controller.py)

The multi-room evaluation refits these policies on the shared source split and charges pilot and verification clips against the same 64-window deadline. The protocol seal records source checksums. [Evaluation protocol](../../docs/RESULTS.md#sealed-multi-room-evaluation-protocol)
