#include "server.h"
#include "client.h"
#include "host.h"

bool hidden;
int frames_left = -1;
int display_width = 1280, display_height = 720;
const char *capture_path;

static void usage(void) {
    puts("alice --data DIR [--profile DIR] [--size WxH] [--hidden] [--frames N]\n"
         "      [--capture frame.png] [--audio-dump mix.wav] [+set name value] [+map gvillage]\n"
         "DIR contains base/pak0.pk3. A profile holds saves and configuration.");
}

static void report(int frame) {
    const playerState_t *ps = &cl.snap.ps;
    printf("NATIVE frame=%d client=%d server=%d map=%s valid=%d entities=%d "
           "time=%d health=%d origin=%.3f,%.3f,%.3f angles=%.3f,%.3f,%.3f\n",
           frame, cls.state, sv.state, cl.mapname, cl.snap.valid, sv.num_entities,
           cl.snap.serverTime, ps->stats[STAT_HEALTH], ps->origin[0], ps->origin[1],
           ps->origin[2], ps->viewangles[0], ps->viewangles[1], ps->viewangles[2]);
}

int main(int argc, char **argv) {
    char commands[4096] = "";
    const char *data = NULL, *profile = NULL;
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
        else if (!strcmp(arg, "--audio-dump")) audio_path = argv[i];
        else if (!strcmp(arg, "--frames")) {
            frames_left = atoi(argv[i]);
            if (frames_left < 1) Sys_Error("Expected a positive frame count");
        } else if (!strcmp(arg, "--size")) {
            if (sscanf(argv[i], "%dx%d", &display_width, &display_height) != 2 ||
                display_width < 320 || display_width > 8192 ||
                display_height < 240 || display_height > 8192)
                Sys_Error("Invalid window size");
        } else Sys_Error("Unknown option %s", arg);
    }
    if (!data) { usage(); return 2; }
    if (capture_path && frames_left < 1) Sys_Error("--capture needs --frames");
    if (!SDL_Init(SDL_INIT_VIDEO | SDL_INIT_EVENTS)) Sys_Error("SDL: %s", SDL_GetError());
    char *pref = profile ? NULL : SDL_GetPrefPath("Alice", "Alice");
    SetRoots(data, profile ? profile : pref);
    SDL_free(pref);
    Loc_Init();
    Com_Init(commands);
    S_Init(qtrue);
    for (int frame = 1; ; ++frame) {
        InputFrame();
        Com_Frame();
        AudioFrame();
        if (frames_left > 0) {
            if (frame == 1 || frame % 60 == 0 || frames_left == 1) report(frame);
            if (!--frames_left) Com_Quit_f();
        }
    }
}
