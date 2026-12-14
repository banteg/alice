#pragma once
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <sys/stat.h>

// Keep UTF-8 all the way from SDL to the native filesystem boundary.
#ifdef _WIN32
typedef struct _stat64 NativeFileInfo;
FILE *NativeFOpen(const char *path, const char *mode);
int NativeStat(const char *path, NativeFileInfo *info);
int NativeRemove(const char *path);
int NativeReplace(const char *source, const char *target);
#else
typedef struct stat NativeFileInfo;
#define NativeFOpen fopen
#define NativeStat stat
#define NativeRemove remove
#define NativeReplace rename
#endif

bool NativeAbsolutePath(const char *directory, char *out, size_t size);
int NativeAvailableKB(uint64_t blocks, uint64_t bytes_per_block);
int NativeFreeSpaceKB(const char *directory);
