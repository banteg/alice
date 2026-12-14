#pragma once
#include <math.h>

// The native input journals were recorded with Apple silicon's atan2f.
// A single ulp can put a heading on the other side of an AngleMod step,
// reversing an actor's turn and changing the subsequent random stream.
static inline float WebAtan2f(float y, float x) {
    const double pi = 3.14159265358979323846;
    const float limit = 0x1.921fb4p+1f; // Largest float no greater than pi.
    if (isnan(x) || isnan(y)) return x + y;
    double ax = fabs((double)x), ay = fabs((double)y);
    double high = ax > ay ? ax : ay;
    double low = ax > ay ? ay : ax;
    double t = high == 0 ? 0 : low == high ? 1 : low / high;

    // Fit atan(t) = t + t^3 P(t^2) on [0,1] to observed float rounding
    // boundaries. Use double precision through the quadrant reduction.
    double s = t * t;
    double p =  0.002935292205649193;
    p = p * s - 0.016440291467376564;
    p = p * s + 0.043355325000938465;
    p = p * s - 0.07566837583126564;
    p = p * s + 0.10674166050979958;
    p = p * s - 0.1421350205129525;
    p = p * s + 0.19994132374914178;
    p = p * s - 0.33333173804990196;
    double a = t + t * s * p;
    if (ay > ax) a = pi / 2 - a;
    if (signbit(x)) a = pi - a;
    return copysignf(a > limit ? limit : (float)a, y);
}
