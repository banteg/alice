#ifndef ALICE_FRAME_CLOCK_H
#define ALICE_FRAME_CLOCK_H

#include <stdint.h>

typedef struct {
    uint64_t deadline;
    unsigned fps;
    unsigned remainder;
} AliceFrameClock;

// Carry fractional nanoseconds between frames. Anchor to the last deadline
// so normal scheduler jitter doesn't accumulate. After a stall (map load,
// sleep, etc.) start a new schedule instead of running catch-up frames.
static inline uint64_t AliceFrameWait(AliceFrameClock *clock, uint64_t now, int limit) {
    unsigned fps = limit <= 0 ? 0 : limit > 1000 ? 1000 : (unsigned)limit;
    if (!fps || fps != clock->fps) {
        *clock = (AliceFrameClock){now, fps, 0};
        return 0;
    }
    unsigned period = 1000000000u / fps;
    clock->remainder += 1000000000u % fps;
    clock->deadline += period + clock->remainder / fps;
    clock->remainder %= fps;
    if (clock->deadline > now) return clock->deadline - now;
    if (now - clock->deadline >= period) {
        clock->deadline = now;
        clock->remainder = 0;
    }
    return 0;
}

#endif
