#include "disk.h"

#define CHECK(test) do { if (!(test)) { fprintf(stderr, "Failed: %s\n", #test); return 1; } } while (0)

int main(void) {
    CHECK(NativeAvailableKB(0, 4096) == 0);
    CHECK(NativeAvailableKB(4096, 0) == 0);
    CHECK(NativeAvailableKB(3, 512) == 1);
    CHECK(NativeAvailableKB(4096 * 1024 - 1, 1) == 4095);
    CHECK(NativeAvailableKB(1024, 4096) == 4096);
    CHECK(NativeAvailableKB(INT32_MAX - 1, 1024) == INT32_MAX - 1);
    CHECK(NativeAvailableKB(INT32_MAX, 1024) == INT32_MAX);
    CHECK(NativeAvailableKB(1ULL << 29, 4096) == INT32_MAX);
    CHECK(NativeAvailableKB(1ULL << 52, 4096) == INT32_MAX);
    CHECK(NativeAvailableKB(UINT64_MAX, UINT64_MAX) == INT32_MAX);
    CHECK(NativeFreeSpaceKB("") == 0);
    return 0;
}
