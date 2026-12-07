#pragma once
#include <math.h>
#include <stddef.h>

typedef struct {
    const unsigned char *data;
    float weight;
} AliceLightSample;

typedef struct {
    AliceLightSample samples[8];
    int count, fallback;
} AliceLightCell;

static inline const unsigned char *AliceGridPoint(const unsigned char *data,
                                                  const int bounds[3], int x, int y, int z) {
    size_t index = x + (size_t)bounds[0] * (y + (size_t)bounds[1] * z);
    const unsigned char *p = data + 8 * index;
    return (p[0] || p[1] || p[2]) ? p : NULL; // black ambient marks solid space
}

// Use the normal trilinear samples wherever possible. Leave the caller's
// world-space point intact for the dynamic lighting pass.
static inline AliceLightCell AliceSampleGrid(const unsigned char *data, const int bounds[3],
                                            const float origin[3], const float spacing[3],
                                            const float inverse[3], const float point[3]) {
    AliceLightCell result = {0};
    int base[3], low[3], high[3];
    float fraction[3];
    if (!data) return result;
    for (int i = 0; i < 3; ++i) {
        if (bounds[i] <= 0 || !isfinite(point[i])) return result;
        float u = (point[i] - origin[i]) * inverse[i];
        u = fminf(fmaxf(u, 0), bounds[i] - 1);
        base[i] = (int)u;
        fraction[i] = u - base[i];
        low[i] = base[i] > 2 ? base[i] - 2 : 0;
        high[i] = base[i] + 3 < bounds[i] ? base[i] + 3 : bounds[i] - 1;
    }
    for (int corner = 0; corner < 8; ++corner) {
        int v[3];
        float weight = 1;
        for (int i = 0; i < 3; ++i) {
            int bit = (corner >> i) & 1;
            v[i] = base[i] + bit;
            weight *= bit ? fraction[i] : 1 - fraction[i];
        }
        // At the outer grid plane, the upper corner has zero weight and
        // lies outside the lump. Never form its address.
        if (weight <= 0) continue;
        const unsigned char *p = AliceGridPoint(data, bounds, v[0], v[1], v[2]);
        if (p) {
            result.samples[result.count].data = p;
            result.samples[result.count++].weight = weight;
        }
    }
    if (result.count) return result;

    // Search a two-cell margin in world units. Alice's vertical spacing
    // differs from its horizontal spacing. Ties follow the BSP storage order.
    float best = INFINITY;
    for (int z = low[2]; z <= high[2]; ++z) {
        for (int y = low[1]; y <= high[1]; ++y) {
            for (int x = low[0]; x <= high[0]; ++x) {
                const unsigned char *p = AliceGridPoint(data, bounds, x, y, z);
                if (!p) continue;
                float dx = origin[0] + spacing[0] * x - point[0];
                float dy = origin[1] + spacing[1] * y - point[1];
                float dz = origin[2] + spacing[2] * z - point[2];
                float distance = dx * dx + dy * dy + dz * dz;
                if (distance < best) {
                    best = distance;
                    result.samples[0].data = p;
                    result.samples[0].weight = 1;
                    result.count = result.fallback = 1;
                }
            }
        }
    }
    return result;
}

// Clamp hue-preservingly after overbright scaling. The vertex path for a
// nearby dynamic light applies that scale when adding its own contribution.
static inline void AliceSphereColor(float rgb[3], int overbrightBits, int dynamic) {
    float scale = (float)(1 << overbrightBits);
    float peak = fmaxf(rgb[0], fmaxf(rgb[1], rgb[2])) * scale;
    float gain = dynamic ? 1 : scale;
    if (peak > 255) gain *= 255 / peak;
    for (int i = 0; i < 3; ++i) rgb[i] *= gain;
}
