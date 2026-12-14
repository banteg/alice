#pragma once
#include <SDL3/SDL.h>

// All command-line switches live outside the original +command parser.
extern SDL_Window *window;
extern bool hidden;
extern const char *capture_path;
extern int frames_left;
extern int display_width, display_height;
extern int start_fullscreen;
extern int step_ms, replay_ms;
int DisplayModes(void);
void InitFiltering(bool supported);
void CaptureFrame(void);
void CaptureNextFrame(const char *path);
bool SelectMedia(const char *media, const char *profile, const char *user_dir,
                 bool choose, bool check);
void RememberMedia(void);
extern bool interactive;
void InputFrame(void);
extern const char *audio_path;
void AudioFrame(void);
void ReplayOpen(const char *name);
bool ReplayActive(void);
bool ReplayFrame(int frame);
#ifdef ALICE_AUTOMATION
extern bool driving;
extern int draw_every, drive_frame;
void ReplayReportModels(int frame);
int SkipDriveDraw(void);
int AliasVectors(void);
int AudioVectors(void);
#endif
