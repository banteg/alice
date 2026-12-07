#pragma once
#include <SDL3/SDL.h>

void PadInit(void);
void PadEvent(const SDL_Event *event);
void PadFrame(bool focus);
void PadShutdown(void);
#ifdef ALICE_AUTOMATION
void VirtualPad(const char *command);
#endif
