// Run the staged engine's prefix scan and weighted picker without loading media.
#include "q_shared.h"
#include "qcommon.h"
#include "alias.h"
#include "host.h"

int AliasVectors(void) {
    static const struct { const char *key; float weight; } sounds[] = {
        {"a", 1}, {"card1", 1}, {"card2", 3}, {"card3", 2},
        {"card_echo", 7}, {"cat_hint", 1}, {"z", 4},
    };
    static const struct { const char *key; int first, last; float sum; } groups[] = {
        {"a", 0, 0, 1}, {"CARD", 1, 3, 6}, {"card2", 2, 2, 3},
        {"card_echo", 4, 4, 7}, {"cat", -1, -1, 0},
        {"missing", -1, -1, 0}, {"z", 6, 6, 4},
        {"01234567890123456789012345678901", -1, -1, 0},
    };
    AliasListNode_t nodes[SDL_arraysize(sounds)] = {0};
    AliasListNode_t *sorted[SDL_arraysize(sounds)];
    AliasList_t list = {0};
    list.num_in_list = SDL_arraysize(sounds);
    list.sorted_list = sorted;
    for (int i = 0; i < list.num_in_list; ++i) {
        sorted[i] = &nodes[i];
        strcpy(nodes[i].alias_name, sounds[i].key);
        snprintf(nodes[i].real_name, sizeof(nodes[i].real_name), "%d", i);
        nodes[i].weight = sounds[i].weight;
        printf("NODE %s %g\n", sounds[i].key, sounds[i].weight);
    }
    for (int i = 0; i < SDL_arraysize(groups); ++i) {
        int lo, hi;
        float sum = -1;
        Alias_ListFindRandomRange(&list, groups[i].key, &lo, &hi, &sum);
        if (lo != groups[i].first || hi != groups[i].last || sum != groups[i].sum) return 1;
        printf("RANGE %s %d %d %g\n", groups[i].key, lo, hi, sum);
    }
    const unsigned seeds[] = {0, 1, 1001, 0x80000000u, 0xffffffffu};
    for (int i = 0; i < SDL_arraysize(seeds); ++i) {
        AliceSeed(seeds[i]);
        printf("SEED %u\n", seeds[i]);
        unsigned seen = 0;
        for (int n = 0; n < 256; ++n) {
            // Mix misses and singleton queries into the weighted sequence.
            const char *key = groups[n % 4 == 0 ? n / 4 % SDL_arraysize(groups) : 1].key;
            const char *pick = Alias_ListFindRandom(&list, key);
            int index = pick ? atoi(pick) : -1;
            if (!strcmp(key, "CARD")) {
                if (index < 1 || index > 3) return 1;
                seen |= 1u << index;
            }
            printf("PICK %s %d\n", key, index);
        }
        if (seen != 14) return 1;
    }
    // Exercise both scan directions at the original 64-entry limit.
    AliasListNode_t many[75] = {0};
    AliasListNode_t *pointers[SDL_arraysize(many)];
    list.sorted_list = pointers;
    list.num_in_list = SDL_arraysize(many);
    for (int i = 0; i < list.num_in_list; ++i) {
        pointers[i] = &many[i];
        snprintf(many[i].alias_name, sizeof(many[i].alias_name), "step%02d", i);
        many[i].weight = 1;
    }
    int lo, hi;
    float sum;
    Alias_ListFindRandomRange(&list, "step", &lo, &hi, &sum);
    return lo != 0 || hi != 63 || sum != 64;
}
