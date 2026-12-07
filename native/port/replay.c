// Small, opt-in harness for the real SDL event queue. Commands go through the
// normal console parser. No player, camera or game state is written here.
#include "q_shared.h"
#include "qcommon.h"
#include "host.h"
#include "disk.h"
#include <errno.h>

static FILE *file;
static char action[32], arg[1024];
static int due, line_number, last_frame;

static long number(const char *text, char **end, long low, long high) {
    errno = 0;
    long value = strtol(text, end, 10);
    if (errno || *end == text || (**end && !isspace((unsigned char)**end)) ||
        value < low || value > high)
        Sys_Error("Invalid number at replay line %d", line_number);
    return value;
}

static void next_action(void) {
    char line[1152];
    while (fgets(line, sizeof(line), file)) {
        ++line_number;
        if (!strchr(line, '\n') && !feof(file)) Sys_Error("Replay line %d too long", line_number);
        char *p = line + strspn(line, " \t\r\n");
        if (!*p || *p == '#') continue;
        char *end = p + strlen(p);
        while (end > p && isspace((unsigned char)end[-1])) *--end = 0;
        due = (int)number(p, &end, due ? due : 1, last_frame);
        int used = 0;
        if (sscanf(end, " %31s %1023[^\r\n]%n", action, arg, &used) != 2 || end[used])
            Sys_Error("Invalid replay line %d", line_number);
        return;
    }
    if (ferror(file)) Sys_Error("Reading replay at line %d", line_number);
    fclose(file);
    file = NULL;
}

void ReplayOpen(const char *name) {
    if (frames_left < 1) Sys_Error("Use --frames with --script");
    last_frame = frames_left;
    file = NativeFOpen(name, "r");
    if (!file) Sys_Error("Cannot open replay %s", name);
    next_action();
}

bool ReplayFrame(int frame) {
    bool changed = false;
    while (file && due == frame) {
        SDL_Event event = {0};
        char *end;
        changed = true;
        printf("INPUT frame=%d %s %s\n", frame, action, arg);
        if (!strcmp(action, "down") || !strcmp(action, "up")) {
            bool down = !strcmp(action, "down");
            event.type = down ? SDL_EVENT_KEY_DOWN : SDL_EVENT_KEY_UP;
            event.key.key = SDL_GetKeyFromName(arg);
            if (!event.key.key) Sys_Error("Unknown key %s", arg);
            event.key.scancode = SDL_GetScancodeFromKey(event.key.key, NULL);
            event.key.down = down;
        } else if (!strcmp(action, "move")) {
            event.type = SDL_EVENT_MOUSE_MOTION;
            event.motion.xrel = (float)number(arg, &end, -32768, 32767);
            event.motion.yrel = (float)number(end, &end, -32768, 32767);
            if (*end) Sys_Error("Invalid mouse movement at line %d", line_number);
        } else if (!strcmp(action, "wheel")) {
            event.type = SDL_EVENT_MOUSE_WHEEL;
            event.wheel.y = (float)number(arg, &end, -1, 1);
            if (*end || !event.wheel.y) Sys_Error("Expected wheel -1 or 1 at line %d", line_number);
        } else if (!strcmp(action, "press") || !strcmp(action, "release")) {
            bool down = !strcmp(action, "press");
            event.type = down ? SDL_EVENT_MOUSE_BUTTON_DOWN : SDL_EVENT_MOUSE_BUTTON_UP;
            event.button.button = (Uint8)number(arg, &end, 1, 5);
            event.button.down = down;
            if (*end) Sys_Error("Invalid mouse button at line %d", line_number);
        } else if (!strcmp(action, "capture")) {
            CaptureNextFrame(arg);
        } else if (!strcmp(action, "cmd")) {
            Cbuf_AddText(arg);
            Cbuf_AddText("\n");
        } else if (strcmp(action, "sample")) {
            Sys_Error("Unknown input action at line %d", line_number);
        }
        if (event.type && !SDL_PushEvent(&event)) Sys_Error("SDL input queue: %s", SDL_GetError());
        next_action();
    }
    return changed;
}
