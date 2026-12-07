#include "aspect.h"
#include <stdio.h>

#define CHECK(expr) do { if (!(expr)) { fprintf(stderr, "%s failed\n", #expr); return 1; } } while (0)

int main(void) {
    CHECK(AliceUIWidth(640, 480) == 640);
    CHECK(AliceUIWidth(1280, 1024) == 1280);
    CHECK(AliceUIWidth(1366, 768) == 1024);
    CHECK(AliceUILeft(1366, 768) == 171);
    CHECK(AliceUILeft(855, 480) == 107);
    CHECK(AliceHorizontalFov(90, 640, 480) == 90);
    CHECK(AliceHorizontalFov(90, 1280, 1024) == 90);
    CHECK(fabs(AliceHorizontalFov(90, 1440, 900) - 100.389) < 0.001);
    CHECK(fabs(AliceHorizontalFov(90, 1920, 1080) - 106.260) < 0.001);
    // Zoom and scripted cameras must retain the same vertical extent too.
    for (int a = 20; a <= 140; a += 5) {
        const double k = 3.14159265358979323846 / 360;
        double wide = tan(AliceHorizontalFov((float)a, 3440, 1440) * k);
        CHECK(fabs(wide * 1440 / 3440 - tan(a * k) * 0.75) < 0.00001);
    }
    return 0;
}
