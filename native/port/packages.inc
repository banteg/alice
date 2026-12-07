// Included after FS_LoadZipFile and paksort. Each successive mount wins.
// Finish one search root before moving to a higher-priority profile or mod.
static const char *const localePaths[MAX_LANGUAGES] = {
    [LANGUAGE_ENGLISH] = "loc/INT",
    [LANGUAGE_GERMAN] = "loc/DEU",
    [LANGUAGE_FRENCH] = "loc/FRA",
    [LANGUAGE_SPANISH] = "loc/ESN",
};
static bool languageMounted;

static bool AliceMountPack(const char *path, const char *dir, const char *name) {
    bool remaster = !Q_stricmp(name, "pak5_mod.pk3") &&
                    !Q_stricmp(dir, BASEGAME) && !strcmp(path, Sys_DefaultCDPath());
    if (remaster && !Cvar_Get("fs_remasteredModels", "1", CVAR_INIT)->integer)
        return false;
    pack_t *pak = FS_LoadZipFile(FS_BuildOSPath(path, dir, name), remaster);
    if (!pak) return false;
    searchpath_t *search = Z_Malloc(sizeof(*search));
    search->pack = pak;
    search->next = fs_searchpaths;
    fs_searchpaths = search;
    return true;
}

static bool AliceMountDirectory(const char *path, const char *dir, const char *subdir) {
    int count;
    char **names = Sys_ListFiles(FS_BuildOSPath(path, dir, subdir), ".pk3", &count);
    if (count > 1) qsort(names, count, sizeof(*names), paksort);
    bool mounted = false;
    for (int i = 0; i < count && i < MAX_PAKFILES; ++i) {
        char name[MAX_OSPATH];
        if (snprintf(name, sizeof(name), "%s%s%s", subdir, *subdir ? "/" : "", names[i])
            >= sizeof(name) || strlen(path) + strlen(dir) + strlen(name) + 2 >= MAX_OSPATH)
            continue;
        if (AliceMountPack(path, dir, name)) mounted = true;
    }
    Sys_FreeFileList(names);
    return mounted;
}

static void AliceMountPacks(const char *path, const char *dir) {
    AliceMountDirectory(path, dir, "");
    const char *stock = Loc_GetLanguagePak();
    if (stock && AliceMountPack(path, dir, stock)) languageMounted = true;
    if (AliceMountDirectory(path, dir, localePaths[g_eLanguage])) languageMounted = true;
}
