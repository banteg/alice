#include "random.h"
#include <stdio.h>
#include <string.h>

int main(int argc, char **argv) {
    const int first[] = {41, 18467, 6334, 26500, 19169};
    for (int i = 0; i < 5; ++i)
        if (AliceRandom() != first[i]) return 1;
    AliceSeed(1);
    if (AliceRandom() != first[0]) return 1;
    if (argc == 1) return 0;
    if (argc != 2 || strcmp(argv[1], "--vectors")) return 2;
    const uint32_t seeds[] = {0, 1, 1001, 0x80000000u, 0xffffffffu};
    for (unsigned i = 0; i < sizeof(seeds) / sizeof(*seeds); ++i) {
        AliceSeed(seeds[i]);
        printf("%u", (unsigned)seeds[i]);
        for (int n = 0; n < 256; ++n) printf(" %d", AliceRandom());
        putchar('\n');
    }
    return 0;
}
