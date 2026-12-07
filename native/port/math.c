// Replacements for the two naked i386 routines shared by all three images.
#include "q_shared.h"

int BoxOnPlaneSide(vec3_t mins, vec3_t maxs, struct cplane_s *plane) {
    vec3_t hi, lo;
    for (int axis = 0; axis < 3; axis++) {
        int negative = (plane->signbits >> axis) & 1;
        hi[axis] = negative ? mins[axis] : maxs[axis];
        lo[axis] = negative ? maxs[axis] : mins[axis];
    }
    return (DotProduct(hi, plane->normal) >= plane->dist ? 1 : 0)
         | (DotProduct(lo, plane->normal) < plane->dist ? 2 : 0);
}

float Q_rsqrt(float value) {
    uint32_t bits;
    float estimate;
    memcpy(&bits, &value, sizeof(bits));
    bits = 0x5f3759dfu - (bits >> 1);
    memcpy(&estimate, &bits, sizeof(bits));
    return estimate * (1.5f - 0.5f * value * estimate * estimate);
}
