#include "frame_clock.h"
#include <stdio.h>

#define CHECK(expr) do { if (!(expr)) { fprintf(stderr, "%s failed\n", #expr); return 1; } } while (0)

int main(void) {
    const int rates[] = {24, 30, 60, 85, 120, 144, 165, 240, 1000};
    AliceFrameClock clock = {0};
    uint64_t start = 9000000000000ull;
    for (unsigned i = 0; i < sizeof(rates) / sizeof(*rates); i++) {
        int fps = rates[i];
        uint64_t now = start;
        CHECK(AliceFrameWait(&clock, now, fps) == 0);
        for (int frame = 1; frame <= 60 * fps; frame++) {
            now += 150000; // time spent drawing
            now += AliceFrameWait(&clock, now, fps);
            CHECK(now - start == frame * 1000000000ull / fps);
            now += frame % 5 * 25000; // wake-up jitter
        }
        start = now;
    }
    CHECK(AliceFrameWait(&clock, start, 60) == 0);
    CHECK(AliceFrameWait(&clock, start + 18000000, 60) == 0);
    CHECK(AliceFrameWait(&clock, start + 19000000, 60) == 14333333);
    start += 8000000000ull;
    CHECK(AliceFrameWait(&clock, start, 60) == 0);
    CHECK(AliceFrameWait(&clock, start + 1000, 60) == 16665666);
    CHECK(AliceFrameWait(&clock, start, 0) == 0);
    CHECK(AliceFrameWait(&clock, start, -2) == 0);
    CHECK(AliceFrameWait(&clock, start, 1000000) == 0);
    CHECK(AliceFrameWait(&clock, start, 1000000) == 1000000);
    const float scales[] = {0.5f, 0.7f, 0.8f};
    const int steps[] = {4, 5, 6, 7, 8, 10, 16, 17, 33, 50};
    AliceTimeScale scaled = {0};
    for (unsigned i = 0; i < sizeof(scales) / sizeof(*scales); ++i) {
        for (unsigned j = 0; j < sizeof(steps) / sizeof(*steps); ++j) {
            int actual = 0;
            for (int frame = 0; frame < 140; ++frame)
                actual += AliceScaleFrame(&scaled, steps[j], scales[i], 0);
            CHECK(actual == (int)(steps[j] * 140 * scales[i] + 0.5f));
            CHECK(AliceScaleFrame(&scaled, 17, 1, 0) == 17);
        }
    }
    CHECK(AliceScaleFrame(&scaled, 7, 0.5f, 0) == 4);
    CHECK(AliceScaleFrame(&scaled, 7, 0.5f, 0) == 3);
    CHECK(AliceScaleFrame(&scaled, 7, 0.5f, 0) == 4);
    CHECK(AliceScaleFrame(&scaled, 7, 0.5f, 12) == 12);
    CHECK(AliceScaleFrame(&scaled, 7, 0.5f, 0) == 4);
    CHECK(AliceScaleFrame(&scaled, 7, 0.7f, 0) == 5);
    CHECK(AliceScaleFrame(&scaled, 7, 0, 0) == 7);
    CHECK(AliceScaleFrame(&scaled, 1, 0.1f, 0) == 1);
    CHECK(AliceScaleFrame(&scaled, 5, 2, 0) == 10);
    return 0;
}
