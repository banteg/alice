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
    }
    for (int i = 0; i < SDL_arraysize(groups); ++i) {
        int lo, hi;
        float sum = -1;
        Alias_ListFindRandomRange(&list, groups[i].key, &lo, &hi, &sum);
        if (lo != groups[i].first || hi != groups[i].last || sum != groups[i].sum) return 1;
    }
    // Indices verified against the 2000 demo. A dash marks a missing alias.
    static const struct { unsigned seed; char picks[257]; } vectors[] = {
        {0u,
         "0221222323234122-312-3236131-3110222322122324223-223-2326212-231"
         "0233232222224332-123-1136222-2320232323323234322-312-2226123-333"
         "0123321322124233-231-2226122-2230333132222334221-212-2226233-233"
         "0333213223224221-232-3236222-3220323232322234223-222-1326333-223"},
        {1u,
         "0223222323234221-211-2116222-2120212332223334122-233-3226231-131"
         "0322233322324331-232-2126323-2220132131322214313-222-2126222-332"
         "0231222123224232-232-2236223-3210232223123234213-323-1116321-112"
         "0321223222224123-322-3236212-1320322222222334322-323-2236221-223"},
        {1001u,
         "0221222221224221-211-3216332-3330212222322234231-321-2326233-212"
         "0221232323324213-212-3126231-3230113111322224323-333-3226321-211"
         "0322223122124221-323-2226331-3220322123122234233-123-2236222-233"
         "0323321221334321-232-2126123-2210233232221324222-223-1326223-322"},
        {2147483648u,
         "0221222323234122-312-3236131-3110222322122324223-223-2326212-231"
         "0233232222224332-123-1136222-2320232323323234322-312-2226123-333"
         "0123321322124233-231-2226122-2230333132222334221-212-2226233-233"
         "0333213223224221-232-3236222-3220323232322234223-222-1326333-223"},
        {4294967295u,
         "0312321121234233-213-2226322-2320333232323314122-333-3326121-331"
         "0222331123224313-333-3126332-2220232233222224323-333-3336323-132"
         "0233132322224212-223-2226323-3330231223123214222-222-3326222-231"
         "0322233222234231-223-2136121-3330122132122234121-323-3326223-213"},
    };
    for (int i = 0; i < SDL_arraysize(vectors); ++i) {
        AliceSeed(vectors[i].seed);
        for (int n = 0; n < 256; ++n) {
            // Mix misses and singleton queries into the weighted sequence.
            const char *key = groups[n % 4 == 0 ? n / 4 % SDL_arraysize(groups) : 1].key;
            const char *pick = Alias_ListFindRandom(&list, key);
            char expected = vectors[i].picks[n];
            if (expected == '-' ? pick != NULL : !pick || pick[0] != expected || pick[1]) {
                fprintf(stderr, "Alias %s changed at seed %u, draw %d\n", key, vectors[i].seed, n);
                return 1;
            }
        }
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
