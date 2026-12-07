#pragma once
#include <stdbool.h>

// Use the renderer's original 256-entry ramps, confined to the SDL drawable.
bool WindowGamma_Init(void);
void WindowGamma_Shutdown(void);
void WindowGamma_Begin(void);
void WindowGamma_Present(void);
void WindowGamma_ReadRGB(unsigned char *pixels, int width, int height);
