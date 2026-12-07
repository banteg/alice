// Find the English retail layout before initializing the recovered filesystem.
// Only the profile is writable. Never scan the machine or copy game content.
#ifdef __APPLE__
#include <CoreGraphics/CGEventSource.h>
#endif
#include "q_shared.h"
#include "qcommon.h"
#include "host.h"
#include "disk.h"

static char data_root[MAX_OSPATH], profile_root[MAX_OSPATH], preference[MAX_OSPATH];

char *Sys_DefaultCDPath(void) { return data_root; }
char *Sys_DefaultBasePath(void) { return profile_root; }

static bool exists(const char *root, const char *file) {
    char path[MAX_OSPATH];
    return SDL_snprintf(path, sizeof(path), "%s/%s", root, file) < sizeof(path) &&
           SDL_GetPathInfo(path, NULL);
}

static bool present(const char *root, const char *file) {
    char path[MAX_OSPATH];
    SDL_PathInfo info;
    if (SDL_snprintf(path, sizeof(path), "%s/%s", root, file) >= sizeof(path) ||
        !SDL_GetPathInfo(path, &info) || info.type != SDL_PATHTYPE_FILE || info.size <= 0)
        return false;
    if (!strstr(file, ".pk3")) return true;
    // A layout check, not the preservation manifest's full-file hash check.
    SDL_IOStream *stream = SDL_IOFromFile(path, "rb");
    if (!stream) return false;
    char signature[4];
    bool ok = SDL_ReadIO(stream, signature, 4) == 4 && !memcmp(signature, "PK\x03\x04", 4);
    SDL_CloseIO(stream);
    return ok;
}

static int detect(const char *choice) {
    if (!*choice || !NativeAbsolutePath(choice, data_root, sizeof(data_root)) ||
        strlen(data_root) >= MAX_OSPATH - MAX_QPATH - 12 || strpbrk(data_root, "\r\n")) {
        SDL_SetError("Cannot open the selected folder, or its path is too long.");
        return 0;
    }
    size_t n = strlen(data_root);
    while (n > 1 && data_root[n - 1] == '/') data_root[--n] = 0;
    // Accept the installation, bin directory or base directory itself.
    if (!present(data_root, "base/pak0.pk3")) {
        char *leaf = strrchr(data_root, '/');
        if (leaf && !SDL_strcasecmp(leaf + 1, "base") && present(data_root, "pak0.pk3"))
            *leaf = 0;
        else if (present(data_root, "bin/base/pak0.pk3"))
            strcat(data_root, "/bin");
        else {
            SDL_SetError("Choose the Alice game folder containing base/pak0.pk3 or bin/base/pak0.pk3.");
            return 0;
        }
    }
    const char *common[] = {"base/pak2.pk3", "base/pak3.pk3", "base/pak4_english.pk3"};
    const char *updated[] = {"base/pak5_mod.pk3", "base/default_pc.cfg", "base/INT/main2.urc",
                             "base/INT/title.urc", "base/INT/newgame2.urc", "base/INT/loadsave2.urc",
                             "base/INT/controls2.urc", "base/INT/quit2.urc", "base/INT/legalplate.tga"};
    for (int i = 0; i < SDL_arraysize(common); ++i)
        if (!present(data_root, common[i])) {
            SDL_SetError("Missing or unreadable %s. Select a complete English installation.", common[i]);
            return 0;
        }
    // The engine prefers large textures when both sets are installed.
    const char *texture = exists(data_root, "base/pak1_large.pk3")
                            ? "base/pak1_large.pk3" : "base/pak1_small.pk3";
    if (!present(data_root, texture)) {
        SDL_SetError("Missing or unreadable textures. Check pak1_large.pk3 or pak1_small.pk3 in base.");
        return 0;
    }
    bool has_update = false;
    for (int i = 0; i < SDL_arraysize(updated); ++i)
        if (exists(data_root, updated[i])) { has_update = true; break; }
    if (has_update) {
        for (int i = 0; i < SDL_arraysize(updated); ++i)
            if (!present(data_root, updated[i])) {
                SDL_SetError("Missing or unreadable %s. Keep the 2011 bin/base folder intact.", updated[i]);
                return 0;
            }
        return 2011;
    }
    return 2000;
}

typedef struct {
    SDL_AtomicInt done;
    char *path;
    char error[512];
} Selection;

// SDL may call this on another thread. Copy strings while they are still valid.
static void SDLCALL selected(void *context, const char *const *files, int filter) {
    Selection *s = context;
    if (!files || (files[0] && !(s->path = SDL_strdup(files[0]))))
        SDL_strlcpy(s->error, SDL_GetError(), sizeof(s->error));
    SDL_SetAtomicInt(&s->done, 1);
}

static int pick(void) {
    for (;;) {
        Selection s = {0};
        SDL_PropertiesID props = SDL_CreateProperties();
        if (!props) Sys_Error("Opening folder picker: %s", SDL_GetError());
        SDL_SetStringProperty(props, SDL_PROP_FILE_DIALOG_TITLE_STRING, "Choose your Alice game folder (2000 or 2011)");
        SDL_SetStringProperty(props, SDL_PROP_FILE_DIALOG_ACCEPT_STRING, "Use folder");
        SDL_ShowFileDialogWithProperties(SDL_FILEDIALOG_OPENFOLDER, selected, &s, props);
        while (!SDL_GetAtomicInt(&s.done)) {
            SDL_PumpEvents();
            SDL_Delay(10);
        }
        SDL_DestroyProperties(props);
        if (*s.error) Sys_Error("Opening folder picker: %s\nYou can also launch with --data DIR.", s.error);
        if (!s.path) return 0; // Cancel leaves any previous selection untouched.
        int year = detect(s.path);
        SDL_free(s.path);
        if (year) return year;
        char why[512];
        SDL_strlcpy(why, SDL_GetError(), sizeof(why));
        if (!SDL_ShowSimpleMessageBox(SDL_MESSAGEBOX_WARNING, "Alice game data", why, NULL))
            Sys_Error("%s", why);
    }
}

static int recall(void) {
    SDL_IOStream *file = SDL_IOFromFile(preference, "rb");
    if (!file) return 0;
    char dir[MAX_OSPATH];
    size_t n = SDL_ReadIO(file, dir, sizeof(dir));
    SDL_CloseIO(file);
    if (!n || n == sizeof(dir) || memchr(dir, 0, n)) return 0;
    dir[n] = 0;
    return detect(dir);
}

static bool game_directory(const char *dir) {
    return exists(dir, "base/pak0.pk3") || exists(dir, "pak0.pk3") ||
           exists(dir, "bin/base/pak0.pk3");
}

static bool shift_held(void) {
#ifdef __APPLE__
    // SDL may not see the key-down event that preceded a Finder launch.
    return CGEventSourceFlagsState(kCGEventSourceStateCombinedSessionState) & kCGEventFlagMaskShift;
#else
    SDL_PumpEvents();
    return SDL_GetModState() & SDL_KMOD_SHIFT;
#endif
}

bool SelectMedia(const char *media, const char *profile, const char *user_dir,
                 bool choose, bool check) {
    char prefs[MAX_OSPATH] = "";
    if (user_dir) {
        if (!*user_dir || SDL_strlcpy(prefs, user_dir, sizeof(prefs)) >= sizeof(prefs))
            Sys_Error("Invalid --user-dir");
    } else if (!media || (!profile && !check)) {
        char *dir = SDL_GetPrefPath("Alice", "Alice");
        if (!dir || SDL_strlcpy(prefs, dir, sizeof(prefs)) >= sizeof(prefs))
            Sys_Error("Cannot open Alice preferences: %s", SDL_GetError());
        SDL_free(dir);
    }
    size_t n = strlen(prefs);
    while (n > 1 && (prefs[n-1] == '/' || prefs[n-1] == '\\')) prefs[--n] = 0;
    if (n && SDL_snprintf(preference, sizeof(preference), "%s/media.txt", prefs) >= sizeof(preference))
        Sys_Error("Preferences path too long");

    int year = 0;
    if (media) {
        year = detect(media);
        if (!year) Sys_Error("%s\n%s", media, SDL_GetError());
    } else {
        if (interactive && shift_held()) choose = true;
        if (!choose) year = recall();
        if (!year) {
            if (!interactive) Sys_Error("No usable Alice installation selected. Supply --data DIR.");
            year = pick();
            if (!year) return false;
        } else preference[0] = 0; // No write on an ordinary relaunch.
    }
    printf("Edition: %d\nMedia: %s\n", year, data_root);
    if (profile) {
        preference[0] = 0;
        if (!*profile || SDL_strlcpy(profile_root, profile, sizeof(profile_root)) >= sizeof(profile_root))
            Sys_Error("Invalid --profile");
    } else if (*prefs) {
        if (SDL_snprintf(profile_root, sizeof(profile_root), "%s/%d", prefs, year) >= sizeof(profile_root))
            Sys_Error("Profile path too long");
    } else if (check) return true;

    if (strlen(profile_root) >= MAX_OSPATH - MAX_QPATH - 8 ||
        game_directory(profile_root) || (user_dir && game_directory(prefs)))
        Sys_Error("Use a separate writable profile directory");
    printf("Profile: %s\n", profile_root);
    if (!check) {
        char path[MAX_OSPATH];
        SDL_snprintf(path, sizeof(path), "%s/base", profile_root);
        if (!SDL_CreateDirectory(path)) Sys_Error("Cannot create %s: %s", path, SDL_GetError());
    }
    return true;
}

void RememberMedia(void) {
    if (!*preference) return;
    char temp[MAX_OSPATH + 8];
    SDL_snprintf(temp, sizeof(temp), "%s.tmp", preference);
    if (!SDL_SaveFile(temp, data_root, strlen(data_root)) || !SDL_RenamePath(temp, preference)) {
        fprintf(stderr, "Could not remember the game folder: %s\n", SDL_GetError());
        SDL_RemovePath(temp);
    }
}
