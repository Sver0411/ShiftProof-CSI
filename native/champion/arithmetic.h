#ifndef SP_ARITHMETIC_H
#define SP_ARITHMETIC_H

#include <float.h>
#include <stdint.h>
#include <string.h>

_Static_assert(sizeof(float) == 4 && FLT_RADIX == 2 && FLT_MANT_DIG == 24 &&
               FLT_MIN_EXP == -125 && FLT_MAX_EXP == 128, "binary32 required");

static inline uint32_t sp_bits(float x)
{
    uint32_t b;
    memcpy(&b, &x, sizeof b);
    return b;
}

static inline float sp_float(uint32_t b)
{
    float x;
    memcpy(&x, &b, sizeof x);
    return x;
}

static inline float sp_abs(float x) { return sp_float(sp_bits(x) & UINT32_C(0x7fffffff)); }
static inline float sp_min(float a, float b) { return a < b ? a : b; }
static inline float sp_max(float a, float b) { return a > b ? a : b; }
static inline int sp_finite(float x) { return (sp_bits(x) & UINT32_C(0x7f800000)) != UINT32_C(0x7f800000); }

float sp_div(float a, float b);
float sp_sqrt(float x);
float sp_log(float x);
float sp_log1p(float x);
float sp_asinh(float x);
float sp_atan2(float y, float x);
#endif
