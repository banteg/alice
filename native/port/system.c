// Local single-player platform services. The original netchan handles loopback.
#include "q_shared.h"
#include "qcommon.h"
#include "host.h"

static char data_root[MAX_OSPATH], profile_root[MAX_OSPATH];
static SDL_SharedObject *game, *client;
static char *clipboard;

void Sys_Error(const char *fmt, ...) {
    va_list args;
    va_start(args, fmt);
    fputs("\nFATAL: ", stderr);
    vfprintf(stderr, fmt, args);
    fputc('\n', stderr);
    va_end(args);
    fflush(NULL);
    exit(1);
}

void Sys_Quit(void) {
    SDL_free(clipboard);
    SDL_Quit();
    exit(0);
}
void Sys_Init(void) {
    Cvar_Set("arch", SDL_GetPlatform());
    Cvar_Set("username", "Alice");
}
void Sys_Print(const char *msg) { fputs(msg, stdout); }
void Sys_DebugPrint(const char *msg) { fputs(msg, stderr); }
int Sys_Milliseconds(void) { return step_ms ? replay_ms : (int)(SDL_GetTicks() & INT32_MAX); }

void SetRoots(const char *media, const char *profile) {
    if (!media || !profile || strlen(media) >= sizeof(data_root) - MAX_QPATH - 8 ||
        strlen(profile) >= sizeof(profile_root) - MAX_QPATH - 8)
        Sys_Error("Missing or excessively long game path");
    SDL_snprintf(data_root, sizeof(data_root), "%s", media);
    SDL_snprintf(profile_root, sizeof(profile_root), "%s", profile);
    char path[MAX_OSPATH];
    SDL_snprintf(path, sizeof(path), "%s/base/pak0.pk3", media);
    if (!SDL_GetPathInfo(path, NULL)) Sys_Error("Cannot find %s", path);
    SDL_snprintf(path, sizeof(path), "%s/base/pak0.pk3", profile);
    if (SDL_GetPathInfo(path, NULL)) Sys_Error("Use a separate writable profile directory");
    SDL_snprintf(path, sizeof(path), "%s/base", profile);
    if (!SDL_CreateDirectory(path)) Sys_Error("Cannot create %s: %s", path, SDL_GetError());
    printf("Media: %s\nProfile: %s\n", data_root, profile_root);
}
char *Sys_DefaultCDPath(void) { return data_root; }
char *Sys_DefaultBasePath(void) { return profile_root; }
void Sys_Mkdir(const char *path) { SDL_CreateDirectory(path); }

char **Sys_ListFiles(const char *dir, const char *ext, int *count) {
    bool folders = ext && !strcmp(ext, "/");
    if (!ext || folders) ext = "";
    char pattern[MAX_OSPATH];
    SDL_snprintf(pattern, sizeof(pattern), "*%s", ext);
    int size = 0;
    *count = 0;
    char **names = SDL_GlobDirectory(dir, pattern, SDL_GLOB_CASEINSENSITIVE, &size);
    if (!names || !size) {
        SDL_free(names);
        return NULL;
    }
    char **list = Z_Malloc((size + 1) * sizeof(*list));
    for (int i = 0; i < size; ++i) {
        char path[MAX_OSPATH];
        SDL_PathInfo info;
        if (SDL_snprintf(path, sizeof(path), "%s/%s", dir, names[i]) >= sizeof(path)) continue;
        if (!SDL_GetPathInfo(path, &info) || folders != (info.type == SDL_PATHTYPE_DIRECTORY)) continue;
        // Both disc installation options may coexist in the preservation directory.
        if (!SDL_strcasecmp(names[i], "pak1_small.pk3")) {
            SDL_snprintf(path, sizeof(path), "%s/pak1_large.pk3", dir);
            if (SDL_GetPathInfo(path, NULL)) continue;
        }
        list[(*count)++] = CopyString(names[i]);
    }
    SDL_free(names);
    list[*count] = NULL;
    return list;
}
void Sys_FreeFileList(char **list) {
    if (!list) return;
    for (char **p = list; *p; ++p) Z_Free(*p);
    Z_Free(list);
}
void Sys_BeginStreamedFile(fileHandle_t f, int readahead) {}
void Sys_EndStreamedFile(fileHandle_t f) {}
int Sys_StreamedRead(void *data, int size, int count, fileHandle_t f) {
    if (size <= 0 || count <= 0 || count > INT32_MAX / size) return 0;
    return FS_Read(data, size * count, f);
}

// Load exactly the modules shipped next to our executable. Game media is data only.
static SDL_FunctionPointer entry(SDL_SharedObject **module, const char *name, const char *symbol) {
    char path[2048];
    const char *base = SDL_GetBasePath();
    if (!base || SDL_snprintf(path, sizeof(path), "%s%s", base, name) >= sizeof(path))
        Sys_Error("Cannot resolve native module %s", name);
    if (!*module) *module = SDL_LoadObject(path);
    if (!*module) Sys_Error("Cannot load %s: %s", path, SDL_GetError());
    SDL_FunctionPointer f = SDL_LoadFunction(*module, symbol);
    if (!f) Sys_Error("Cannot resolve %s: %s", symbol, SDL_GetError());
    return f;
}
void *Sys_GetGameAPI(void *parms) {
    return ((void *(*)(void *))entry(&game, GAME_MODULE, "GetGameAPI"))(parms);
}
void *Sys_GetCGameAPI(void) {
    return ((void *(*)(void))entry(&client, CLIENT_MODULE, "GetCGameAPI"))();
}
void Sys_UnloadGame(void) {
    if (game) SDL_UnloadObject(game);
    game = NULL;
}
void Sys_UnloadCGame(void) {
    if (client) SDL_UnloadObject(client);
    client = NULL;
}
char *Sys_GetWholeClipboard(void) {
    SDL_free(clipboard);
    clipboard = SDL_GetClipboardText();
    return clipboard ? clipboard : "";
}
void Sys_SetClipboard(const char *text) { SDL_SetClipboardText(text); }
void NET_Sleep(int msec) { if (msec > 0) SDL_Delay(msec); }
void Sys_SendPacket(int length, const void *data, netadr_t to) {}
qboolean Sys_IsLANAddress(netadr_t addr) { return addr.type == NA_LOOPBACK; }
qboolean Sys_StringToAdr(const char *s, netadr_t *a) { return qfalse; }

// Windows-only shell handoff, console window and platform account services.
void Sys_ShellOpen(const char *file, const char *args) { Com_Printf("External launch disabled: %s\n", file); }
void Sys_ShowConsole(int level, qboolean quitOnClose) {}
void Sys_BeginProfiling(void) {}
void Sys_UnlockAchievement(int achievement) {}
void Sys_SaveConfigFile(const void *buffer, int length) {}
void Sys_SaveMemoryFile(const char *name, const void *buffer, int length) {}
qboolean SaveRegistryInfo(qboolean user, const char *key, void *buf, unsigned long size) { return qfalse; }
qboolean LoadRegistryInfo(qboolean user, const char *key, void *buf, unsigned long *size) { return qfalse; }
