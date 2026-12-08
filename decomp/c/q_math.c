// C experiments for the two x86 math routines. Compile with the Win32 project flags.
#include "q_shared.h"

float Q_rsqrt(float x) {
    union { float f; unsigned bits; } estimate;
    double half = 0.5 * x;
    double y;

    estimate.f = x;
    estimate.bits = 0x5f3759dfu - (estimate.bits >> 1);
    y = estimate.f;

    // The x87 routine forms these three products separately before subtracting.
    return (float)(1.5 * y - (half * y) * (y * y));
}

int BoxOnPlaneSide(vec3_t mins, vec3_t maxs, cplane_t *p) {
    double hi = 0, lo = 0;
    int axis;

    for (axis = 0; axis < 3; ++axis) {
        double normal = p->normal[axis];
        if (p->signbits & (1 << axis)) {
            hi += normal * mins[axis];
            lo += normal * maxs[axis];
        } else {
            hi += normal * maxs[axis];
            lo += normal * mins[axis];
        }
    }
    return (hi >= p->dist) | ((lo < p->dist) << 1);
}
