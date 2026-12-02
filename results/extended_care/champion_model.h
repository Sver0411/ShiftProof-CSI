#ifndef SP_CHAMPION_MODEL_H
#define SP_CHAMPION_MODEL_H
#include "policy.h"
#include "model_core.h"
static const sp_calibration sp_source_calibration = {
    .fall=0x1.c526980000000p-1f,
    .routine={0x1.6b851e0000000p-1f,0x1.0000000000000p-1f,0x1.428f5c0000000p-1f},
    .shape_anchor={-0x1.c09d380000000p-3f,-0x1.d17b520000000p-3f,-0x1.bc68360000000p-3f,-0x1.05939c0000000p-2f},
    .shape_scale={0x1.74c77a0000000p+0f,0x1.9b17be0000000p+0f,0x1.4b2c280000000p+0f,0x1.8f07b60000000p+0f},
    .shape_basis={{0x1.e684c60000000p-2f,0x1.f332660000000p-2f,-0x1.27c9120000000p-1f,-0x1.cd37c80000000p-2f},{-0x1.08776c0000000p-1f,-0x1.06c6ee0000000p-1f,-0x1.dd53ee0000000p-2f,-0x1.0145cc0000000p-1f}},
    .shape_cut=0x1.ca7bf00000000p-3f,
    .weak_floor=0x1.ad7f2a0000000p-24f,
    .clutter_cut={0x1.1cd4ec0000000p-2f,0x1.e13f860000000p+3f},
    .watch={0x1.99999a0000000p-3f,0x1.99999a0000000p-3f,0x1.99999a0000000p-3f,0x1.3333340000000p-3f},
    .correctness={{0x1.822fa20000000p-2f,0x1.d9b74c0000000p-2f,-0x1.5eaf080000000p-4f,-0x1.28fbfe0000000p-2f},{0x1.d4dace0000000p-2f,0x1.5b5d120000000p-1f,0x1.c1ad140000000p-4f,-0x1.546cc60000000p-1f},{0x1.a83a320000000p-2f,0x1.18b0120000000p-1f,-0x1.44cca40000000p-2f,0x1.2abb4c0000000p-7f}},
};
#endif
