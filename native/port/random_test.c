#include "random.h"
#include <stdio.h>

int main(void) {
    const int first[] = {41, 18467, 6334, 26500, 19169};
    for (int i = 0; i < 5; ++i)
        if (AliceRandom() != first[i]) return 1;
    AliceSeed(1);
    if (AliceRandom() != first[0]) return 1;
    // FNV-1a over 256 successive draws (one integer per step). The tagged
    // preservation suite compared every draw with eight original x86 images.
    static const struct { uint32_t seed, expected; } vectors[] = {
        {0u, 0xdce47011u},
        {1u, 0xaa02f19fu},
        {1001u, 0x50b1cf04u},
        {2147483648u, 0xdce47011u},
        {4294967295u, 0x6ee4c829u},
    };
    for (unsigned i = 0; i < sizeof(vectors) / sizeof(*vectors); ++i) {
        AliceSeed(vectors[i].seed);
        uint32_t hash = 2166136261u;
        for (int n = 0; n < 256; ++n)
            hash = (hash ^ (uint32_t)AliceRandom()) * 16777619u;
        if (hash != vectors[i].expected) {
            fprintf(stderr, "Random sequence changed for seed %u\n", (unsigned)vectors[i].seed);
            return 1;
        }
    }
    return 0;
}
