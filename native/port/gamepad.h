#pragma once
#include <SDL3/SDL.h>

void PadRegisterSettings(void);
void PadInit(void);
void PadEvent(const SDL_Event *event);
void PadFrame(bool focus);
void PadShutdown(void);
enum { PAD_LT = SDL_GAMEPAD_BUTTON_COUNT, PAD_RT };
typedef enum { PAD_MENU, PAD_SAVE, PAD_ASSIGN, PAD_BROWSE, PAD_GRID, PAD_BIND, PAD_WAIT } pad_hints_t;
void DrawPadHints(SDL_Gamepad *pad, pad_hints_t mode, SDL_GamepadButton confirm, int labels);
const char *PadButtonName(SDL_Gamepad *pad, int labels, int physical);
const char *PadBindingLabel(const char *command);
const char *PadDiagramCommand(int key);
const char *PadDiagramGlyph(int key);
bool PadClearBinding(const char *command);
void PadDrawHints(void);
bool PadNavigatingMenu(void);

typedef enum {
    GYRO_IDLE, GYRO_STILL, GYRO_OK, GYRO_MOVED, GYRO_UNAVAILABLE,
    GYRO_INTERRUPTED, GYRO_CLEARED
} gyro_status_t;
void GyroRegister(void);
void GyroConnect(SDL_Gamepad *pad, SDL_JoystickID device);
void GyroDisconnect(void);
void GyroSample(const SDL_GamepadSensorEvent *event);
void GyroFrame(bool focus, bool playing, float dt);
void GyroMove(void);
gyro_status_t GyroStatus(void);
void DrawGyroStatus(gyro_status_t status);

void VirtualPad(const char *command);
SDL_Joystick *VirtualPadAttach(const char *name, bool gyro);
void VirtualPadShutdown(void);
