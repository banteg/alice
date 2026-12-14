#pragma once
#include <SDL3_mixer/SDL_mixer.h>

bool StreamMusic(MIX_Track *track, const void *record, int size, SDL_AudioSpec *spec, Sint64 *frames);
