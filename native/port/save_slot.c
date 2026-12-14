// A save is several retail files. Stage the whole set, record which originals
// exist, then move the originals aside before publishing *any* replacements.
// Removing the rollback record commits the set. Until then recovery can be
// repeated, even when the previous recovery itself was interrupted.
#include "save_slot.h"
#include "disk.h"
#include <errno.h>
#include <string.h>
#if defined(_WIN32)
#include <io.h>
#elif !defined(__EMSCRIPTEN__)
#include <fcntl.h>
#include <unistd.h>
#endif

enum { LEVEL, PLAYER, IMAGE, SERVER, COUNT };
static const char *const extensions[COUNT] = { "sav", "spv", "tga", "ssv" };

typedef struct {
    char live[1024], stage[1024], backup[1024];
} Part;

typedef struct {
    Part parts[COUNT];
    char journal[1024], prepared[1024], current[1024], work[1024];
} Slot;

static bool valid(const char *name) {
    return *name && strlen(name) < 64 && !strstr(name, "..") && !strpbrk(name, "/\\:");
}

// directory includes the final separator. Never let a truncated path refer
// to a different save, even on a profile close to the OS path limit.
static bool paths(Slot *s, const char *directory, const char *slot) {
    if (!valid(slot) || strlen(directory) + strlen(slot) + 20 >= sizeof(s->work))
        return false;
    snprintf(s->work, sizeof(s->work), "%s.alice", directory);
    snprintf(s->current, sizeof(s->current), "%scurrent.spv", directory);
    snprintf(s->journal, sizeof(s->journal), "%s.alice/rollback", directory);
    snprintf(s->prepared, sizeof(s->prepared), "%s.alice/prepare", directory);
    for (int i = 0; i < COUNT; ++i) {
        Part *p = &s->parts[i];
        snprintf(p->live, sizeof(p->live), "%s%s.%s", directory, slot, extensions[i]);
        snprintf(p->stage, sizeof(p->stage), "%s" SAVE_STAGE ".%s", directory, extensions[i]);
        snprintf(p->backup, sizeof(p->backup), "%s.alice/%s.%s.bak", directory, slot, extensions[i]);
    }
    return true;
}

static bool discard(const char *path) {
    return NativeRemove(path) == 0 || errno == ENOENT;
}

static int present(const char *path) {
    NativeFileInfo st;
    if (NativeStat(path, &st)) return errno == ENOENT ? 0 : -1;
    return (st.st_mode & S_IFMT) == S_IFREG ? 1 : -1;
}

bool SaveSlotClose(FILE *file) {
    bool ok = !ferror(file) && fflush(file) == 0;
#ifdef _WIN32
    if (ok && _commit(_fileno(file))) ok = false;
#elif !defined(__EMSCRIPTEN__)
    if (ok && fsync(fileno(file))) ok = false;
#endif
    return fclose(file) == 0 && ok;
}

static bool syncFolder(const char *path) {
#if defined(_WIN32) || defined(__EMSCRIPTEN__)
    // MoveFileExW uses WRITE_THROUGH. IDBFS persists changes after the frame.
    (void)path;
    return true;
#else
    int fd = open(path, O_RDONLY | O_DIRECTORY);
    if (fd < 0) return false;
    bool ok = fsync(fd) == 0;
    close(fd);
    return ok;
#endif
}

static bool copyPlayer(const char *from, const char *to) {
    FILE *in = NativeFOpen(from, "rb");
    if (!in) return errno == ENOENT && discard(to);
    FILE *out = NativeFOpen(to, "wb");
    bool ok = out != NULL;
    unsigned char block[8192];
    while (ok) {
        size_t n = fread(block, 1, sizeof(block), in);
        if (!n) break;
        ok = fwrite(block, 1, n, out) == n;
    }
    if (ferror(in)) ok = false;
    if (fclose(in)) ok = false;
    if (out && !SaveSlotClose(out)) ok = false;
    return ok;
}

bool SaveSlotRestorePlayer(const char *directory, const char *slot) {
    Slot s;
    if (!paths(&s, directory, slot)) return false;
    Part *p = &s.parts[PLAYER];
    int exists = present(p->live);
    if (!exists) return discard(s.current);
    return exists == 1 && copyPlayer(p->live, p->stage) && !NativeReplace(p->stage, s.current);
}

bool SaveSlotRecover(const char *directory) {
    char marker[1024], name[64];
    if (snprintf(marker, sizeof(marker), "%s.alice/rollback", directory) >= (int)sizeof(marker))
        return false;
    FILE *file = NativeFOpen(marker, "rb");
    if (!file) return errno == ENOENT;
    int mask = fgetc(file);
    size_t n = fread(name, 1, sizeof(name), file);
    bool ok = !ferror(file) && n && n < sizeof(name) && !memchr(name, 0, n);
    fclose(file);
    if (!ok || mask < 0 || mask >= (1 << COUNT)) return false;
    name[n] = 0;
    Slot s;
    if (!paths(&s, directory, name)) return false;
    for (int i = 0; i < COUNT; ++i) {
        Part *p = &s.parts[i];
        if (!(mask & (1 << i))) {
            if (!discard(p->live)) return false;
        } else {
            // A missing backup means this file was never moved or has
            // already been restored. Require the original in either case.
            int backup = present(p->backup);
            if (backup < 0 || (backup ? NativeReplace(p->backup, p->live) : present(p->live) != 1))
                return false;
        }
    }
    return syncFolder(directory) && syncFolder(s.work) && !NativeRemove(marker) && syncFolder(s.work);
}

bool SaveSlotBegin(const char *directory, const char *slot) {
    Slot s;
    if (!paths(&s, directory, slot) || !SaveSlotRecover(directory)) return false;
    for (int i = 0; i < COUNT; ++i) {
        Part *p = &s.parts[i];
        if (!discard(p->stage)) return false;
        int exists = present(p->live);
        if (exists < 0) return false;
        if (exists) {
            // A directory rename can replace even a read-only file on Unix.
            // Honor the same write permissions as the original save path.
            FILE *fp = NativeFOpen(p->live, "r+b");
            if (!fp || fclose(fp)) return false;
        }
    }
    return copyPlayer(s.current, s.parts[PLAYER].stage);
}

static bool publish(const char *directory, Slot *s, const char *slot) {
    int old = 0, next = 0;
    for (int i = 0; i < COUNT; ++i) {
        Part *p = &s->parts[i];
        int exists = present(p->live);
        if (exists < 0) return false;
        if (exists) old |= 1 << i;
        NativeFileInfo st;
        if (NativeStat(p->stage, &st)) {
            if (errno != ENOENT) return false;
        } else {
            if ((st.st_mode & S_IFMT) != S_IFREG || st.st_size <= 0) return false;
            next |= 1 << i;
        }
    }
    if (!(next & (1 << LEVEL)) || !(next & (1 << SERVER))) return false;

    // Clear earlier backups before making the marker visible. No primary
    // files have changed yet. A failure from here follows the same rollback
    // path as a cold start.
    for (int i = 0; i < COUNT; ++i)
        if (!discard(s->parts[i].backup)) return false;
    FILE *file = NativeFOpen(s->prepared, "wb");
    if (!file) return false;
    bool ok = fputc(old, file) != EOF && fputs(slot, file) >= 0;
    if (!SaveSlotClose(file) || !ok || !syncFolder(s->work) ||
        NativeReplace(s->prepared, s->journal) || !syncFolder(s->work)) return false;
    for (int i = 0; i < COUNT; ++i) {
        Part *p = &s->parts[i];
        if ((old & (1 << i)) && NativeReplace(p->live, p->backup)) return false;
    }
    if (!syncFolder(directory) || !syncFolder(s->work)) return false;
    for (int i = 0; i < COUNT; ++i) {
        Part *p = &s->parts[i];
        if ((next & (1 << i)) && NativeReplace(p->stage, p->live)) return false;
    }
    return syncFolder(directory) && syncFolder(s->work) && !NativeRemove(s->journal) && syncFolder(s->work);
}

bool SaveSlotFinish(const char *directory, const char *slot, bool complete) {
    Slot s;
    if (!paths(&s, directory, slot)) return false;
    if (complete && publish(directory, &s, slot)) return true;
    for (int i = 0; i < COUNT; ++i) discard(s.parts[i].stage);
    return false;
}

void SaveSlotForget(const char *directory, const char *slot) {
    Slot s;
    if (!paths(&s, directory, slot)) return;
    for (int i = 0; i < COUNT; ++i) discard(s.parts[i].backup);
}
