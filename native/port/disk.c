// Filesystem quotas are a host concern. The game checks for 4 MiB before saving.
#include <stdint.h>

#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#else
#include <sys/statvfs.h>
#endif

int NativeFreeSpaceKB(const char *directory) {
#ifdef _WIN32
    WCHAR path[32768];
    ULARGE_INTEGER available;
    if (!MultiByteToWideChar(CP_UTF8, MB_ERR_INVALID_CHARS, directory, -1, path, 32768) ||
        !GetDiskFreeSpaceExW(path, &available, NULL, NULL)) return 0;
    uint64_t kb = available.QuadPart / 1024;
#else
    struct statvfs info;
    if (statvfs(directory, &info)) return 0;
    uint64_t kb = (uint64_t)info.f_bavail * info.f_frsize / 1024;
#endif
    return kb > INT32_MAX ? INT32_MAX : (int)kb;
}
