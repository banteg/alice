#include "server.h"
#include "client.h"
#include "host.h"
#include <errno.h>

bool hidden;
int frames_left = -1;
int step_ms, replay_ms = 1;
int display_width = 1280, display_height = 720;
const char *capture_path;

static void usage(void) {
    puts("alice --data DIR [--profile DIR] [--size WxH] [--hidden] [--frames N]\n"
         "      [--step MS] [--script events.txt] [--capture frame.png] [--audio-dump mix.wav]\n"
         "      [+set name value] [+map gvillage]\n"
         "--step advances the engine clock once per frame (1 to 100 ms). Use with --frames.\n"
         "DIR contains base/pak0.pk3. A profile holds saves and configuration.");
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
    printf("NATIVE frame=%d client=%d server=%d map=%s valid=%d entities=%d "
           "time=%d health=%d origin=%.3f,%.3f,%.3f angles=%.3f,%.3f,%.3f "
           "cinematic=%d menu=%d gui=%d cursor=%d,%d intro=%d move=%d "
           "ground=%d velocity=%.3f,%.3f,%.3f skill=%d mana=%d held=",
           frame, cls.state, sv.state, cl.mapname, cl.snap.valid, sv.num_entities,
           cl.snap.serverTime, ps->stats[STAT_HEALTH], ps->origin[0], ps->origin[1],
           ps->origin[2], ps->viewangles[0], ps->viewangles[1], ps->viewangles[2],
           ps->stats[STAT_CINEMATIC], UI_MenuUp(), in_guimouse, (int)cl.guiMouseX,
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

int main(int argc, char **argv) {
    char commands[4096] = "";
    const char *data = NULL, *profile = NULL, *script = NULL;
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
        if (++i == argc) Sys_Error("Missing value for %s", arg);
        if (!strcmp(arg, "--data")) data = argv[i];
        else if (!strcmp(arg, "--profile")) profile = argv[i];
        else if (!strcmp(arg, "--capture")) capture_path = argv[i];
        else if (!strcmp(arg, "--script")) script = argv[i];
        else if (!strcmp(arg, "--audio-dump")) audio_path = argv[i];
        else if (!strcmp(arg, "--frames")) frames_left = positive(argv[i], INT32_MAX - 1, arg);
        else if (!strcmp(arg, "--step")) step_ms = positive(argv[i], 100, arg);
        else if (!strcmp(arg, "--size")) {
            char extra;
            if (sscanf(argv[i], "%5dx%5d%c", &display_width, &display_height, &extra) != 2 ||
                display_width < 320 || display_width > 8192 ||
                display_height < 240 || display_height > 8192)
                Sys_Error("Invalid window size");
        } else Sys_Error("Unknown option %s", arg);
    }
    if (!data) { usage(); return 2; }
    if (capture_path && frames_left < 1) Sys_Error("--capture needs --frames");
    if (step_ms && (frames_left < 1 || frames_left > (INT32_MAX - 1) / step_ms))
        Sys_Error("--step needs a bounded --frames count");
    if (!SDL_Init(SDL_INIT_VIDEO | SDL_INIT_EVENTS)) Sys_Error("SDL: %s", SDL_GetError());
    char *pref = profile ? NULL : SDL_GetPrefPath("Alice", "Alice");
    SetRoots(data, profile ? profile : pref);
    SDL_free(pref);
    if (script) ReplayOpen(script);
    Loc_Init();
    Com_Init(commands);
    S_Init(qtrue);
    for (int frame = 1; ; ++frame) {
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
}
