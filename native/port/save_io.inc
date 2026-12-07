// Included by qcommon/files.c. The archiver writes each field separately
// and seeks back to fill in every object's size. The real FILE stays open
// throughout, so the handle is reserved and open failures are immediate.
#include <limits.h>

static int AliceBufferArchive(const char *path) {
    size_t n = strlen(path);
    const char prefix[] = SAVEGAME_DIRECTORY "/";
    const char suffix[] = "." SAVEGAME_GAME_EXTENSION;
    return n > (sizeof(prefix) - 1) + (sizeof(suffix) - 1) &&
           !strncmp(path, prefix, sizeof(prefix) - 1) &&
           !strcmp(path + n - (sizeof(suffix) - 1), suffix);
}

// On allocation failure or a seek outside the buffer, finish on disk
// using the same stream and cursor. A normal close needs no final seek.
static int AliceDrainArchive(fileHandleData_t *fh, int resume) {
    FILE *out = fh->handleFiles.file.o;
    int at = fh->memoryPos, length = fh->memoryLength;
    int ok = !length || fwrite(fh->memoryBuffer, 1, length, out) == (size_t)length;
    free(fh->memoryBuffer);
    FS_ResetMemoryFile(fh, 0);
    if (ok && resume && at != length) ok = !fseek(out, at, SEEK_SET);
    return ok;
}

static int AliceBufferWrite(fileHandleData_t *fh, const void *src, int len) {
    if (!len) return 1;
    if (len < 0 || len > INT_MAX - fh->memoryPos) return 0;
    int end = fh->memoryPos + len;
    if (end > fh->memorySize) {
        int size = fh->memorySize ? fh->memorySize : 65536;
        while (size < end) size = size > INT_MAX / 2 ? end : size * 2;
        byte *next = realloc(fh->memoryBuffer, size);
        if (!next) return 0;
        fh->memoryBuffer = next;
        fh->memorySize = size;
    }
    memcpy(fh->memoryBuffer + fh->memoryPos, src, len);
    fh->memoryPos = end;
    if (end > fh->memoryLength) fh->memoryLength = end;
    return 1;
}

static int FS_SeekMemoryFile(int mode, fileHandleData_t *fh, long offset) {
    int base = mode == SEEK_CUR ? fh->memoryPos : mode == SEEK_END ? fh->memoryLength : 0;
    if (offset < -base || offset > fh->memoryLength - base) {
        if (!AliceDrainArchive(fh, 1)) return -1;
        return fseek(fh->handleFiles.file.o, offset, mode);
    }
    fh->memoryPos = base + (int)offset;
    return 0;
}
