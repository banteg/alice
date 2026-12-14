// Filesystem quotas are a host concern. The game checks for 4 MiB before saving.
#include "disk.h"
#include <stdlib.h>
#include <string.h>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>

static bool wide(const char *s, WCHAR *out, int size) {
    return MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, s, -1, out, size) != 0;
}

FILE *NativeFOpen(const char *path, const char *mode) {
    WCHAR name[1024], flags[16];
    if (!wide(path, name, 1024) || !wide(mode, flags, 16)) return NULL;
    return _wfopen(name, flags);
}

int NativeStat(const char *path, NativeFileInfo *info) {
    WCHAR name[1024];
    return wide(path, name, 1024) ? _wstat64(name, info) : -1;
}

int NativeRemove(const char *path) {
    WCHAR name[1024];
    return wide(path, name, 1024) ? _wremove(name) : -1;
}

int NativeReplace(const char *source, const char *target) {
    WCHAR from[1024], to[1024];
    return wide(source, from, 1024) && wide(target, to, 1024) &&
           MoveFileExW(from, to, MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH) ? 0 : -1;
}
#elif !defined(__EMSCRIPTEN__)
#include <sys/statvfs.h>
#endif

// The engine's signed KiB count saturates just below 2 TiB. Check the
// limit before multiplying so even the largest block counts cannot wrap.
int NativeAvailableKB(uint64_t blocks, uint64_t bytes_per_block) {
    if (!bytes_per_block) return 0;
    if (blocks > (uint64_t)INT32_MAX * 1024 / bytes_per_block) return INT32_MAX;
    return (int)(blocks * bytes_per_block / 1024);
}

int NativeFreeSpaceKB(const char *directory) {
#ifdef __EMSCRIPTEN__
    extern int WebStorageKB(void);
    return WebStorageKB();
#elif defined(_WIN32)
    WCHAR path[32768];
    ULARGE_INTEGER available;
    if (!wide(directory, path, 32768) ||
        !GetDiskFreeSpaceExW(path, &available, NULL, NULL)) return 0;
    return NativeAvailableKB(available.QuadPart, 1);
#else
    struct statvfs info;
    if (statvfs(directory, &info)) return 0;
    return NativeAvailableKB(info.f_bavail, info.f_frsize);
#endif
}

// A saved installation must still resolve when the next launch has a different cwd.
bool NativeAbsolutePath(const char *directory, char *out, size_t size) {
#ifdef _WIN32
    WCHAR path[32768], absolute[32768];
    if (!wide(directory, path, 32768)) return false;
    DWORD n = GetFullPathNameW(path, 32768, absolute, NULL);
    if (!n || n >= 32768 || !WideCharToMultiByte(CP_UTF8, WC_ERR_INVALID_CHARS, absolute,
                                               -1, out, (int)size, NULL, NULL)) return false;
    for (char *p = out; *p; ++p) if (*p == '\\') *p = '/';
    return true;
#else
    char *absolute = realpath(directory, NULL);
    if (!absolute) return false;
    size_t len = strlen(absolute);
    if (len < size) memcpy(out, absolute, len + 1);
    free(absolute);
    return len < size;
#endif
}
