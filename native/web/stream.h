#pragma once
#include <stdbool.h>

// These adapters are used only for the separately packaged web release.
// A user-selected installation always follows the original loaders.
bool StreamedMedia(void);
bool StreamTexture(const void *encoded, int size, void *rgba, int width, int height);
void *StreamWave(const void *encoded, int size, int *length);
