// The UI artwork and the camera's horizontal angles were authored at 4:3.
// Use drawable pixels throughout. The extra pixel of an odd gutter goes right.
#ifndef ALICE_ASPECT_H
#define ALICE_ASPECT_H

#include <math.h>

static inline int AliceUIWidth(int width, int height) {
    int canvas = height * 4 / 3;
    return width > canvas ? canvas : width;
}

static inline int AliceUILeft(int width, int height) {
    return (width - AliceUIWidth(width, height)) / 2;
}

static inline float AliceHorizontalFov(float angle, int width, int height) {
    if (height <= 0 || width * 3 <= height * 4 || angle <= 0 || angle >= 180)
        return angle;
    const double half = 3.14159265358979323846 / 360.0;
    return (float)(atan(tan(angle * half) * (3.0 * width) / (4.0 * height)) / half);
}

#endif
