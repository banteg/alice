// Each prefix of the publication sequence represents a different power loss.
// CTest owns the isolated slot-test directory, including the hidden staging dir.
#include "save_slot.h"
#include "disk.h"
#include <stdlib.h>
#include <string.h>

#define CHECK(condition) do { if (!(condition)) { \
    fprintf(stderr, "line %d: %s\n", __LINE__, #condition); exit(1); \
} } while (0)
#define DIR "slot-test/"
#define WORK DIR ".alice/"

static const char *const live[] = { DIR "slot.sav", DIR "slot.spv", DIR "slot.tga", DIR "slot.ssv" };
static const char *const old[] = { WORK "slot.sav.bak", WORK "slot.spv.bak", WORK "slot.tga.bak", WORK "slot.ssv.bak" };
static const char *const next[] = { WORK "next.sav", WORK "next.spv", WORK "next.tga", WORK "next.ssv" };

static void put(const char *path, int value) {
    FILE *f = NativeFOpen(path, "wb");
    CHECK(f && fputc(value, f) != EOF && !fclose(f));
}

static int get(const char *path) {
    FILE *f = NativeFOpen(path, "rb");
    if (!f) return EOF;
    int result = fgetc(f);
    CHECK(!fclose(f));
    return result;
}

static void interrupt(int mask, int moves) {
    for (int i = 0; i < 4; ++i) {
        NativeRemove(old[i]);
        NativeRemove(live[i]);
        if (mask & (1 << i)) put(live[i], i);
        put(next[i], i + 10);
    }
    FILE *journal = NativeFOpen(WORK "rollback", "wb");
    CHECK(journal && fputc(mask, journal) != EOF && fputs("slot", journal) >= 0 && !fclose(journal));
    for (int i = 0; i < 4 && i < moves; ++i)
        if (mask & (1 << i)) CHECK(!NativeReplace(live[i], old[i]));
    for (int i = 0; i < moves - 4; ++i) CHECK(!NativeReplace(next[i], live[i]));
    CHECK(SaveSlotRecover(DIR));
    CHECK(SaveSlotRecover(DIR));
    for (int i = 0; i < 4; ++i) CHECK(get(live[i]) == ((mask & (1 << i)) ? i : EOF));
}

int main(void) {
    for (int moves = 0; moves <= 8; ++moves) {
        interrupt(0, moves);  // brand new slot
        interrupt(9, moves);  // no thumbnail or player
        interrupt(15, moves);
    }
    NativeRemove(DIR "current.spv");
    CHECK(SaveSlotBegin(DIR, "slot"));
    put(next[0], 10);
    CHECK(!SaveSlotFinish(DIR, "slot", true)); // missing server file
    CHECK(SaveSlotBegin(DIR, "slot"));
    put(next[0], 10);
    put(next[3], 13);
    CHECK(!SaveSlotFinish(DIR, "slot", false)); // writer reported an error
    for (int i = 0; i < 4; ++i) CHECK(get(live[i]) == i);
    CHECK(SaveSlotBegin(DIR, "slot"));
    put(next[0], 10);
    put(next[3], 13);
    CHECK(SaveSlotFinish(DIR, "slot", true));
    CHECK(get(live[0]) == 10 && get(live[3]) == 13);
    CHECK(get(live[1]) == EOF && get(live[2]) == EOF);
    for (int i = 0; i < 4; ++i) CHECK(get(old[i]) == i);
    put(DIR "current.spv", 42);
    CHECK(SaveSlotRestorePlayer(DIR, "slot") && get(DIR "current.spv") == EOF);
    put(DIR "current.spv", 12);
    CHECK(SaveSlotBegin(DIR, "slot"));
    put(next[0], 20);
    put(next[3], 23);
    CHECK(SaveSlotFinish(DIR, "slot", true));
    CHECK(get(live[1]) == 12 && get(old[1]) == EOF);
    put(DIR "current.spv", 100);
    CHECK(SaveSlotRestorePlayer(DIR, "slot") && get(DIR "current.spv") == 12);
    SaveSlotForget(DIR, "slot");
    for (int i = 0; i < 4; ++i) CHECK(get(old[i]) == EOF);
    return 0;
}
