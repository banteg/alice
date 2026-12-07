#pragma once

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

enum { ALICE_RAND_MAX = 32767 };
void AliceSeed(uint32_t seed);
int AliceRandom(void);

#ifdef __cplusplus
}
#endif
