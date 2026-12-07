// Included in files.c, where the pack index and zip positions are private.
// Keep both names addressable, and preserve the directory, pure-pack checksum,
// and search priority of the original archive. A corrected entry takes priority.
static const struct {
    const char *requested;
    const char *stored;
} skinAliases[] = {
    {"models/characters/cardguard_club/skin01.ftx",    "models/characters/cardguard/cardguard_club/skin01.ftx"},
    {"models/characters/cardguard_diamond/skin02.ftx", "models/characters/cardguard/cardguard_diamond/skin02.ftx"},
    {"models/characters/cardguard_heart/skin04.ftx",   "models/characters/cardguard/cardguard_heart/skin04.ftx"},
    {"models/characters/cardguard_spade/skin03.ftx",   "models/characters/cardguard/cardguard_spade/skin03.ftx"},
    {"models/characters/cheshire/skin01.ftx",          "models/characters/cheshire_cat/skin01.ftx"},
    {"models/characters/cheshire/skin02.ftx",          "models/characters/cheshire_cat/skin02.ftx"},
    {"models/characters/cheshire/skin02g.ftx",         "models/characters/cheshire_cat/skin02g.ftx"},
    {"models/characters/mock_turtle/mshell.ftx",       "models/characters/morckturtle/mshell.ftx"},
    {"models/characters/mock_turtle/mturt.ftx",        "models/characters/morckturtle/mturt.ftx"},
};

enum { skinAliasCount = sizeof(skinAliases) / sizeof(skinAliases[0]) };

static const fileInPack_t *SkinInPack(const pack_t *pack, const char *name) {
    for (const fileInPack_t *p = pack->hashTable[FS_HashFileName(name)]; p; p = p->next)
        if (!FS_FilenameCompare(p->name, name)) return p;
    return NULL;
}

static void IndexRemasteredSkins(pack_t *pack) {
    fileInPack_t *alias = pack->buildBuffer + pack->numfiles;
    for (int i = 0; i < skinAliasCount; ++i) {
        const char *name = skinAliases[i].requested;
        const fileInPack_t *source = SkinInPack(pack, skinAliases[i].stored);
        if (!source || SkinInPack(pack, name)) continue;
        long bucket = FS_HashFileName(name);
        *alias = *source;
        Q_strncpyz(alias->name, name, sizeof(alias->name));
        alias->next = pack->hashTable[bucket];
        pack->hashTable[bucket] = alias++;
    }
}
