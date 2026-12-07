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

static void report(int frame) {
    const playerState_t *ps = &cl.snap.ps;
    printf("NATIVE frame=%d client=%d server=%d map=%s valid=%d entities=%d "
           "time=%d health=%d origin=%.3f,%.3f,%.3f angles=%.3f,%.3f,%.3f "
           "cinematic=%d menu=%d gui=%d cursor=%d,%d intro=%d move=%d "
           "ground=%d velocity=%.3f,%.3f,%.3f skill=%d\n",
           frame, cls.state, sv.state, cl.mapname, cl.snap.valid, sv.num_entities,
           cl.snap.serverTime, ps->stats[STAT_HEALTH], ps->origin[0], ps->origin[1],
           ps->origin[2], ps->viewangles[0], ps->viewangles[1], ps->viewangles[2],
           ps->stats[STAT_CINEMATIC], UI_MenuUp(), in_guimouse, (int)cl.guiMouseX,
           (int)cl.guiMouseY, GetIntroStage(), ps->pm_type, ps->groundEntityNum,
           ps->velocity[0], ps->velocity[1], ps->velocity[2], Cvar_VariableIntegerValue("skill"));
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
