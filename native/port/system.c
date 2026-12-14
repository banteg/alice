// Local single-player platform services. The original netchan handles loopback.
#ifdef __APPLE__
#include <CoreFoundation/CoreFoundation.h>
#endif
#include "q_shared.h"
#include "qcommon.h"
#include "host.h"
#include "gamepad.h"
#include "frame_clock.h"

#ifndef __EMSCRIPTEN__
static SDL_SharedObject *game, *client;
#endif
static char *clipboard;

void Sys_Error(const char *fmt, ...) {
    va_list args;
    va_start(args, fmt);
    char message[4096];
    SDL_vsnprintf(message, sizeof(message), fmt, args);
    va_end(args);
    fprintf(stderr, "\nFATAL: %s\n", message);
    fflush(NULL);
    if (interactive)
        SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_ERROR, "Alice", message, window);
    exit(1);
}

void Sys_Quit(void) {
    SDL_free(clipboard);
    PadShutdown();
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

void Sys_PaceFrame(int limit) {
#ifdef __EMSCRIPTEN__
    // The worker is scheduled by the browser, never sleep inside Com_Frame.
    return;
#else
    static AliceFrameClock clock;
    if (step_ms) return;
    Uint64 wait = AliceFrameWait(&clock, SDL_GetTicksNS(), limit);
    if (wait) SDL_DelayNS(wait);
#ifdef ALICE_AUTOMATION
    if (frames_left > 0)
        printf("PACE fps=%d time=%llu wait=%llu\n", limit,
               (unsigned long long)SDL_GetTicksNS(), (unsigned long long)wait);
#endif
#endif
}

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

#ifndef __EMSCRIPTEN__
// Apps carry code in Contents/Frameworks. In a directory install both
// modules live beside the executable. Never look in the working or media tree.
static void module_path(char *path, size_t size, const char *name) {
#ifdef __APPLE__
    CFBundleRef bundle = CFBundleGetMainBundle();
    if (bundle && CFBundleGetIdentifier(bundle)) {
        CFURLRef dir = CFBundleCopyPrivateFrameworksURL(bundle);
        bool ok = dir && CFURLGetFileSystemRepresentation(dir, true, (UInt8 *)path, size);
        if (dir) CFRelease(dir);
        if (!ok || SDL_strlcat(path, "/", size) >= size || SDL_strlcat(path, name, size) >= size)
            Sys_Error("Cannot resolve bundled module %s", name);
        return;
    }
#endif
    const char *base = SDL_GetBasePath();
    if (!base || SDL_snprintf(path, size, "%s%s", base, name) >= size)
        Sys_Error("Cannot resolve native module %s", name);
}

static SDL_FunctionPointer entry(SDL_SharedObject **module, const char *name, const char *symbol) {
    char path[2048];
    module_path(path, sizeof(path), name);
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
#endif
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
qboolean SaveRegistryInfo(qboolean user, const char *key, void *buf, unsigned long size) { return qfalse; }
qboolean LoadRegistryInfo(qboolean user, const char *key, void *buf, unsigned long *size) { return qfalse; }
