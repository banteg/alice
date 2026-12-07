#include "random.h"

// Each original image links its own CRT. Keep the engine, game and client
// streams separate so renderer noise cannot reseed the simulation. All
// recovered callers run on the main thread.
static uint32_t state = 1;

void AliceSeed(uint32_t seed) {
    state = seed;
}

int AliceRandom(void) {
    state = state * 214013u + 2531011u;
    return (int)((state >> 16) & ALICE_RAND_MAX);
}
