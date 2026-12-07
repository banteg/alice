#include "lighting.h"
#include <stdio.h>

#define CHECK(condition) do { if (!(condition)) { \
    fprintf(stderr, "Lighting test failed at %d, %s\n", __LINE__, #condition); return 1; \
} } while (0)

int main(void) {
    const int dims[] = {7, 7, 7};
    const float origin[] = {-100, -200, -300};
    const float spacing[] = {64, 64, 128}, inverse[] = {1.f/64, 1.f/64, 1.f/128};
    unsigned char grid[7*7*7*8] = {0};
    const float point[] = {60, -40, 20}; // halfway between indices 2 and 3
    #define SAMPLE(p) AliceSampleGrid(grid, dims, origin, spacing, inverse, p)
    #define RED(x,y,z) grid[8*((x) + 7*((y) + 7*(z)))]
    CHECK(SAMPLE(point).count == 0);
    RED(6,2,2) = 255; // beyond the search radius
    CHECK(SAMPLE(point).count == 0);
    RED(2,2,1) = 3;
    RED(0,2,2) = 7; // nearer than the previous point in world units
    AliceLightCell cell = SAMPLE(point);
    CHECK(cell.fallback && cell.count == 1 && cell.samples[0].data[0] == 7);
    RED(2,2,2) = 2;
    cell = SAMPLE(point);
    CHECK(!cell.fallback && cell.count == 1 && cell.samples[0].weight == .125f);
    for (int i = 0; i < 7*7*7; ++i) grid[8*i] = 1;
    cell = SAMPLE(point);
    CHECK(cell.count == 8 && cell.samples[7].data == &RED(3,3,3));
    for (int i = 0; i < 8; ++i) CHECK(cell.samples[i].weight == .125f);
    const float outside[] = {5000, 5000, 5000};
    cell = SAMPLE(outside);
    CHECK(cell.count == 1 && cell.samples[0].data == &RED(6,6,6));
    const int single[] = {1, 1, 1};
    cell = AliceSampleGrid(grid, single, origin, spacing, inverse, point);
    CHECK(cell.count == 1 && cell.samples[0].data == grid);
    for (int bits = 0; bits <= 2; ++bits) {
        float normal[] = {400, 200, 100}, dynamic[] = {400, 200, 100};
        AliceSphereColor(normal, bits, 0);
        AliceSphereColor(dynamic, bits, 1);
        CHECK(normal[0] == 255 && normal[1] == 127.5f && normal[2] == 63.75f);
        for (int i = 0; i < 3; ++i) CHECK(normal[i] == dynamic[i] * (1 << bits));
        float dim[] = {5, 10, 20};
        AliceSphereColor(dim, bits, 0);
        CHECK(dim[0] == 5 * (1 << bits));
    }
    return 0;
}
