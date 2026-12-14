#pragma once

#include <math.h>

static inline float AliceEffectScale(float scale, float rate, float seconds) {
    return (float)(scale * exp(rate * seconds));
}
