#include "will.h"

#include <math.h>
#include <stdio.h>

#define CHECK(expr) do { if (!(expr)) { fprintf(stderr, "%s failed\n", #expr); return 1; } } while (0)

int main(void) {
    const int steps[] = {4, 7, 10, 11, 12, 16, 33, 50, 75, 100, 250, 1000};
    const float gains[2][4] = {{12.75f, 4.25f, 0, 0}, {3, 1, 0, 0}};
    for (int legacy = 0; legacy <= 1; ++legacy) {
        for (int skill = 0; skill < 4; ++skill) {
            for (unsigned i = 0; i < sizeof(steps) / sizeof(*steps); ++i) {
                float will = 0;
                int step = steps[i];
                for (int time = step; time < 10000 + step; time += step) {
                    will = AliceRefillWill(will, 100, skill, time, step, legacy);
                    CHECK(AliceRefillWill(will, 100, skill, time, 0, legacy) == will);
                }
                CHECK(fabsf(will - gains[legacy][skill]) < 0.0001f);
            }
        }
    }
    CHECK(AliceRefillWill(99.5f, 100, 0, 1000, 50, 0) == 100);
    CHECK(AliceRefillWill(9.9f, 100, 1, 1000, 50, 0) == 10);
    CHECK(AliceRefillWill(37, 100, 1, 1000, 50, 0) == 37);
    CHECK(AliceRefillWill(4.99f, 5, 1, 1000, 50, 0) == 5);
    CHECK(AliceRefillWill(0, 100, 0, 0, 50, 0) == 0);
    CHECK(AliceRefillWill(0, 100, 0, 1050, 50, 0) == 0);
    return 0;
}
