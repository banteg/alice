#include "server.h"
#include "client.h"
#include "host.h"
#include "gamepad.h"
#include <errno.h>
#ifdef _WIN32
#include <SDL3/SDL_main.h> // Convert the Windows command line to UTF-8.
#endif

bool hidden, interactive;
int frames_left = -1;
int step_ms, replay_ms = 1;
int display_width, display_height;
int start_fullscreen = -1;
const char *capture_path;

static void usage(void) {
    puts("alice [--data DIR | --choose-data] [--profile DIR | --user-dir DIR]\n"
         "      [--check-data] [--language en|de|fr|es] [--size WxH] [--fullscreen | --windowed]\n"
         "      [--hidden] [--frames N]\n"
         "      [--step MS] [--script events.txt] [--capture frame.png] [--audio-dump mix.wav]\n"
#ifdef ALICE_AUTOMATION
         "      [--drive [--draw-every N]]  read controls and bounded frame steps from stdin\n"
#endif
         "      [+set name value] [+map gvillage]\n"
         "F11 or Alt/Command-Return toggles desktop fullscreen. The profile remembers the mode.\n"
         "--size sets the custom window size in points. Use +set r_mode 0 to select it.\n"
         "Use +set r_highDpi 0 for a one-pixel-per-point window. Hidden captures use exact pixels.\n"
         "--step advances the engine clock once per frame (1 to 100 ms). Use with --frames.\n"
         "Choose an English Alice installation, its bin directory or base folder.\n"
         "Use --language to select installed dialogue, menus and subtitles. English is the default.\n"
         "Without --data, use the last selection or ask for a folder. Hold Shift to change it.\n"
         "--user-dir stores the selection and separate 2000 and 2011 profiles.\n"
         "--profile uses one explicit profile without changing the saved selection.\n"
         "--check-data checks the layout without launching the game or saving the selection.");
}

static int positive(const char *text, int limit, const char *option) {
    char *end;
    errno = 0;
    long n = strtol(text, &end, 10);
    if (errno || *end || n < 1 || n > limit) Sys_Error("Invalid %s value: %s", option, text);
    return (int)n;
}

// Compare inventory by configstring. The same item can have a different
// numeric index after a level change or a fresh-process restore.
static void report_item(int index) {
    if (index <= 0 || index >= MAX_ITEMS) return;
    const char *name = CL_ConfigString(CS_ITEMS + index);
    for (; name && *name; ++name)
        putchar(isspace((unsigned char)*name) || *name == ',' ? '_' : *name);
}

// Observe the server on either side of serialization, before the next
// physics step. In particular, the Pandemonium autosave is made in motion.
void NativeArchiveSample(const char *action) {
    if (frames_left < 1 || !sv.gentities || !sv.gentities->client) return;
    const playerState_t *ps = &sv.gentities->client->ps;
    printf("ARCHIVE %s slot=%s time=%d health=%d mana=%d "
           "origin=%.9g,%.9g,%.9g velocity=%.9g,%.9g,%.9g angles=%.9g,%.9g,%.9g\n",
           action, svs.gameName, svs.time, ps->stats[STAT_HEALTH], ps->stats[STAT_MANA],
           ps->origin[0], ps->origin[1], ps->origin[2],
           ps->velocity[0], ps->velocity[1], ps->velocity[2],
           ps->viewangles[0], ps->viewangles[1], ps->viewangles[2]);
}

static void report(int frame) {
    const playerState_t *ps = &cl.snap.ps;
#ifdef ALICE_AUTOMATION
    ReplayReportModels(frame);
#endif
    printf("NATIVE frame=%d client=%d server=%d map=%s valid=%d entities=%d "
           "time=%d health=%d origin=%.3f,%.3f,%.3f angles=%.3f,%.3f,%.3f "
           "cinematic=%d menu=%d title=%d gui=%d cursor=%d,%d intro=%d move=%d "
           "ground=%d velocity=%.3f,%.3f,%.3f skill=%d mana=%d held=",
           frame, cls.state, sv.state, cl.mapname, cl.snap.valid, sv.num_entities,
           cl.snap.serverTime, ps->stats[STAT_HEALTH], ps->origin[0], ps->origin[1],
           ps->origin[2], ps->viewangles[0], ps->viewangles[1], ps->viewangles[2],
           ps->stats[STAT_CINEMATIC], UI_MenuUp(), UI_TitleMenuActive(), in_guimouse, (int)cl.guiMouseX,
           (int)cl.guiMouseY, GetIntroStage(), ps->pm_type, ps->groundEntityNum,
           ps->velocity[0], ps->velocity[1], ps->velocity[2], Cvar_VariableIntegerValue("skill"),
           ps->stats[STAT_MANA]);
    if (cl.snap.valid) report_item(ps->activeItems[ITEM_NAME_WEAPON_RIGHT]);
    fputs(" inventory=", stdout);
    bool first = true;
    for (int i = 0; cl.snap.valid && i < MAX_INVENTORY; ++i) {
        int index = ps->inventory_name_index[i];
        if (index <= 0) continue;
        if (!first) putchar(',');
        report_item(index);
        first = false;
    }
    putchar('\n');
}

static void run_frame(int frame) {
#ifdef ALICE_AUTOMATION
    drive_frame = frame;
#endif
    replay_ms += step_ms;
    bool scripted = ReplayFrame(frame);
    InputFrame();
    Com_Frame();
    AudioFrame();
    if (frames_left > 0) {
        if (scripted || frame == 1 || frame % 60 == 0 || frames_left == 1) report(frame);
        if (!--frames_left) Com_Quit_f();
    }
}

#ifdef __EMSCRIPTEN__
#include <emscripten.h>
EMSCRIPTEN_KEEPALIVE int AliceFrame(void) {
    static int frame;
    run_frame(++frame);
    if (in_guimouse || UI_MenuUp() || UI_TitleMenuActive()) return 1;
    if (cls.state == CA_ACTIVE && cl.snap.valid && !cl.snap.ps.stats[STAT_CINEMATIC]) return 2;
    return 0;
}
#endif

int main(int argc, char **argv) {
    char commands[4096] = "";
    const char *data = NULL, *profile = NULL, *user_dir = NULL, *script = NULL;
    language_t language = LANGUAGE_ENGLISH;
    bool choose = false, check = false;
    setvbuf(stdout, NULL, _IOLBF, 0);
    for (int i = 1; i < argc; ++i) {
        const char *arg = argv[i];
        if (arg[0] == '+') {
            for (; i < argc; ++i) {
                if (strlen(commands) + strlen(argv[i]) + 4 >= sizeof(commands))
                    Sys_Error("Command line too long");
                bool quote = strchr(argv[i], ' ') != NULL;
                if (quote) strcat(commands, "\"");
                strcat(commands, argv[i]);
                strcat(commands, quote ? "\" " : " ");
            }
            break;
        }
        if (!strcmp(arg, "--help")) { usage(); return 0; }
        if (!strcmp(arg, "--hidden")) { hidden = true; continue; }
        if (!strcmp(arg, "--fullscreen") || !strcmp(arg, "--windowed")) {
            if (start_fullscreen != -1) Sys_Error("Choose --fullscreen or --windowed once");
            start_fullscreen = !strcmp(arg, "--fullscreen");
            continue;
        }
#ifdef ALICE_AUTOMATION
        if (argc == 2 && !strcmp(arg, "--alias-vectors")) return AliasVectors();
        if (argc == 2 && !strcmp(arg, "--audio-vectors")) return AudioVectors();
        if (!strcmp(arg, "--drive")) { driving = true; continue; }
#endif
        if (!strcmp(arg, "--choose-data")) { choose = true; continue; }
        if (!strcmp(arg, "--check-data")) { check = true; continue; }
        if (++i == argc) Sys_Error("Missing value for %s", arg);
        if (!strcmp(arg, "--data")) data = argv[i];
        else if (!strcmp(arg, "--language")) {
            if (!SDL_strcasecmp(argv[i], "en")) language = LANGUAGE_ENGLISH;
            else if (!SDL_strcasecmp(argv[i], "de")) language = LANGUAGE_GERMAN;
            else if (!SDL_strcasecmp(argv[i], "fr")) language = LANGUAGE_FRENCH;
            else if (!SDL_strcasecmp(argv[i], "es")) language = LANGUAGE_SPANISH;
            else Sys_Error("Invalid language %s. Use en, de, fr or es.", argv[i]);
        }
        else if (!strcmp(arg, "--profile")) profile = argv[i];
        else if (!strcmp(arg, "--user-dir")) user_dir = argv[i];
        else if (!strcmp(arg, "--capture")) capture_path = argv[i];
        else if (!strcmp(arg, "--script")) script = argv[i];
        else if (!strcmp(arg, "--audio-dump")) audio_path = argv[i];
        else if (!strcmp(arg, "--frames")) frames_left = positive(argv[i], INT32_MAX - 1, arg);
        else if (!strcmp(arg, "--step")) step_ms = positive(argv[i], 100, arg);
#ifdef ALICE_AUTOMATION
        else if (!strcmp(arg, "--draw-every")) draw_every = positive(argv[i], 240, arg);
#endif
        else if (!strcmp(arg, "--size")) {
            char extra;
            if (sscanf(argv[i], "%5dx%5d%c", &display_width, &display_height, &extra) != 2 ||
                display_width < 320 || display_width > 8192 ||
                display_height < 240 || display_height > 8192)
                Sys_Error("Invalid window size");
        } else Sys_Error("Unknown option %s", arg);
    }
    if (choose && (data || hidden || check)) Sys_Error("--choose-data needs an interactive launch without --data");
    if (profile && user_dir) Sys_Error("Use --profile or --user-dir, not both");
    if (capture_path && frames_left < 1) Sys_Error("--capture needs --frames");
    if (step_ms && (frames_left < 1 || frames_left > (INT32_MAX - 1) / step_ms))
        Sys_Error("--step needs a bounded --frames count");
#ifdef ALICE_AUTOMATION
    if (draw_every && !driving) Sys_Error("--draw-every needs --drive");
    if (driving && (!hidden || !profile || !step_ms || script || check))
        Sys_Error("--drive needs --hidden, --profile, --step and --frames without --script or --check-data");
#endif
    interactive = !hidden && !check && !data;
    if (hidden) SDL_SetHint(SDL_HINT_MAC_BACKGROUND_APP, "1");
    // Cocoa can interrupt a transition while a previous Space closes. Let
    // SDL finish and retry it before the renderer consumes the drawable.
    else SDL_SetHint(SDL_HINT_VIDEO_SYNC_WINDOW_OPERATIONS, "1");
    SDL_SetAppMetadata("American McGee's Alice", NULL, "dev.banteg.alice");
    SDL_InitFlags subsystems = SDL_INIT_EVENTS;
#ifndef __EMSCRIPTEN__
    subsystems |= SDL_INIT_VIDEO;
#endif
    if (!check && !SDL_Init(subsystems)) Sys_Error("SDL: %s", SDL_GetError());
    if (!SelectMedia(data, profile, user_dir, choose, check) || check) {
        SDL_Quit();
        return 0;
    }
    if (script) ReplayOpen(script);
    Loc_Init();
    g_eLanguage = language;
    Com_Init(commands);
    PadRegisterSettings();
#ifndef __EMSCRIPTEN__
    if (!hidden && !script) PadInit();
#endif
    RememberMedia();
    S_Init(qtrue);
#ifdef __EMSCRIPTEN__
    // The worker yields between ticks so input, rendering and storage can advance.
    return 0;
#else
    for (int frame = 1; ; ++frame) run_frame(frame);
#endif
}
