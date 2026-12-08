#pragma once
#include <SDL3/SDL.h>

void PadRegisterSettings(void);
void PadInit(void);
void PadEvent(const SDL_Event *event);
void PadFrame(bool focus);
void PadShutdown(void);
typedef enum { PAD_MENU, PAD_SAVE, PAD_ASSIGN } pad_hints_t;
void DrawPadHints(SDL_Gamepad *pad, pad_hints_t mode, SDL_GamepadButton confirm, int labels);
void PadDrawHints(void);
#ifdef ALICE_AUTOMATION
void VirtualPad(const char *command);
#endif
