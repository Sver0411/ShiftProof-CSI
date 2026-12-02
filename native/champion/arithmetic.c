#include "arithmetic.h"

/* Supported nonzero operands are normal binary32. Underflow flushes to +0.
 * Throughout the DSP zero-denominator cases are guarded by the caller. */
float sp_div(float a, float b)
{
    uint32_t x = sp_bits(a), y = sp_bits(b);
    int ex = (int)((x >> 23) & 255), ey = (int)((y >> 23) & 255);
    if (!ex || !ey) return 0;
    int exponent = ex - ey + 127;
    uint64_t n = (x & UINT32_C(0x7fffff)) | UINT32_C(0x800000);
    uint32_t d = (y & UINT32_C(0x7fffff)) | UINT32_C(0x800000);
    if (n < d) { n <<= 1; --exponent; }
    n <<= 23;
    uint32_t q = (uint32_t)(n / d);
    uint32_t twice = 2 * (uint32_t)(n - (uint64_t)q * d);
    q += twice > d || (twice == d && (q & 1));
    if (q == UINT32_C(0x1000000)) { q >>= 1; ++exponent; }
    if (exponent < 1) return 0;
    if (exponent > 254) return sp_float(((x ^ y) & UINT32_C(0x80000000)) | UINT32_C(0x7f7fffff));
    return sp_float(((x ^ y) & UINT32_C(0x80000000)) |
                    ((uint32_t)exponent << 23) | (q & UINT32_C(0x7fffff)));
}

float sp_sqrt(float x)
{
    if (x <= 0) return 0;
    float r = sp_float((sp_bits(x) >> 1) + UINT32_C(0x1fc00000));
    for (int i = 0; i < 5; ++i) r = .5f * (r + sp_div(x, r));
    return r;
}

/* ln(m) = 2 atanh((m-1)/(m+1)), with m in [1,2). */
float sp_log(float x)
{
    uint32_t bits = sp_bits(x);
    int e = (int)((bits >> 23) & 255) - 127;
    float m = sp_float((bits & UINT32_C(0x7fffff)) | UINT32_C(0x3f800000));
    float u = sp_div(m-1, m+1), p = u*u;
    float t = 1.f/13;
    static const float inverse[] = {1.f/11, 1.f/9, 1.f/7, 1.f/5, 1.f/3};
    for (int k = 0; k < 5; ++k) t = inverse[k] + p*t;
    return (float)e * 0x1.62e430p-1f + (2*u)*(1+p*t);
}

float sp_log1p(float x)
{
    /* Avoid cancellation for a small nonnegative x. */
    return x < 0x1p-10f ? x * (1 - x * (.5f - x * (1.f/3))) : sp_log(1+x);
}

float sp_asinh(float x)
{
    float a = sp_abs(x);
    float square = a*a;
    float out = sp_log1p(a + sp_div(square, 1+sp_sqrt(1+square)));
    return x < 0 ? -out : out;
}

float sp_atan2(float y, float x)
{
    const float quarter = 0x1.921fb6p-1f, half = 0x1.921fb6p+0f, pi = 0x1.921fb6p+1f;
    float a = sp_abs(x), b = sp_abs(y);
    if (a == 0 && b == 0) return 0;
    float u = sp_div(sp_min(a, b), sp_max(a, b));
    int reduce = u > 0x1.a8279ap-2f;
    if (reduce) u = sp_div(u-1, u+1);
    float v = -u*u;
    float t = 1.f/15;
    static const float inverse[] = {1.f/13, 1.f/11, 1.f/9, 1.f/7, 1.f/5, 1.f/3};
    for (int k = 0; k < 6; ++k) t = inverse[k] + v*t;
    float angle = u*(1+v*t);
    if (reduce) angle += quarter;
    if (b > a) angle = half-angle;
    if (x < 0) angle = pi-angle;
    return y < 0 ? -angle : angle;
}
