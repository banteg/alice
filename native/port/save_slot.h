#pragma once
#include <stdbool.h>
#include <stdio.h>

// The archive format and visible filenames stay unchanged. Only the server's
// synchronous save path uses this private location under the profile.
#define SAVE_STAGE ".alice/next"
bool SaveSlotRecover(const char *directory);
bool SaveSlotBegin(const char *directory, const char *slot);
bool SaveSlotFinish(const char *directory, const char *slot, bool complete);
bool SaveSlotRestorePlayer(const char *directory, const char *slot);
void SaveSlotForget(const char *directory, const char *slot);
bool SaveSlotClose(FILE *stream);
