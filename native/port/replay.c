// Small, opt-in harness for the real SDL event queue. Commands go through the
// normal console parser. No player, camera or game state is written here.
#ifdef ALICE_AUTOMATION
#include "server.h"
#else
#include "q_shared.h"
#endif
#include "client.h"
#include "host.h"
#include "gamepad.h"
#include "disk.h"
#include <errno.h>

static FILE *file;
static char action[32], arg[1024];
static int due, line_number, last_frame;

bool ReplayActive(void) {
#ifdef ALICE_AUTOMATION
    if (driving) return true;
#endif
    return last_frame != 0;
}

static long number(const char *text, char **end, long low, long high) {
    errno = 0;
    long value = strtol(text, end, 10);
    if (errno || *end == text || (**end && !isspace((unsigned char)**end)) ||
        value < low || value > high)
        Sys_Error("Invalid number at replay line %d", line_number);
    return value;
}

static float motion_delta(const char *text, char **end) {
    errno = 0;
    float value = strtof(text, end);
    if (errno || *end == text || (**end && !isspace((unsigned char)**end)) ||
        !isfinite(value) || value < -32768 || value > 32767)
        Sys_Error("Invalid mouse movement at replay line %d", line_number);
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

#ifdef ALICE_AUTOMATION
bool driving;
static bool sample_models;

// Snapshot diagnostics for moving platforms, pickups and character animation.
// Observe the same entities supplied to the client, after this tick's inputs.
void ReplayReportModels(int frame) {
    if (!sample_models) return;
    sample_models = false;
    if (!cl.snap.valid) return;
    for (int i = 0; i < cl.snap.numEntities; ++i) {
        int slot = (cl.snap.parseEntitiesNum + i) & (MAX_PARSE_ENTITIES - 1);
        const entityState_t *es = &cl.parseEntities[slot];
        if (es->modelindex <= 0 || es->modelindex >= MAX_MODELS) continue;
        const char *name = CL_ConfigString(CS_MODELS + es->modelindex);
        if (!name || !*name) continue;
        printf("MODEL frame=%d entity=%d parent=%d origin=%.3f,%.3f,%.3f angles=%.3f,%.3f,%.3f anim=%d pose=%d",
               frame, es->number, es->parent, es->netorigin[0], es->netorigin[1],
               es->netorigin[2], es->netangles[0], es->netangles[1], es->netangles[2],
               es->anim, es->frame);
        // Attached models send a local offset. Report the local game's current
        // collision origin separately when the same attachment is still live.
        if (es->parent != ENTITYNUM_NONE && sv.state == SS_GAME && sv.gentities &&
            es->number >= 0 && es->number < sv.num_entities) {
            const gentity_t *ent = SV_GentityNum(es->number);
            if (ent->inuse && ent->s.number == es->number &&
                ent->s.modelindex == es->modelindex && ent->s.parent == es->parent)
                printf(" world=%.3f,%.3f,%.3f", ent->currentOrigin[0],
                       ent->currentOrigin[1], ent->currentOrigin[2]);
        }
        printf(" name=%s\n", name);
    }
}

// The parent may queue several real SDL events for the next tick. Time
// stands still until it sends "step N". No console command channel.
static bool drive_event(int frame) {
    static int through;
    if (frame <= through) return false;
    char line[1152];
    if (!fgets(line, sizeof(line), stdin)) Sys_Error("Driver disconnected at frame %d", frame);
    ++line_number;
    if (!strchr(line, '\n')) Sys_Error("Incomplete driver line %d", line_number);
    line[strcspn(line, "\r\n")] = 0;
    if (!strcmp(line, "stop")) Com_Quit_f();
    if (!strncmp(line, "step ", 5)) {
        char *end;
        int count = (int)number(line + 5, &end, 1, frames_left);
        if (*end) Sys_Error("Invalid step at line %d", line_number);
        through = frame + count - 1;
        return false;
    }
    int used = 0;
    if (sscanf(line, "%31s %1023[^\r\n]%n", action, arg, &used) != 2 || line[used] ||
        !strcmp(action, "cmd"))
        Sys_Error("Invalid driver action at line %d", line_number);
    return true;
}
#endif

static bool pending(int frame) {
#ifdef ALICE_AUTOMATION
    if (driving) return drive_event(frame);
#endif
    return file && due == frame;
}

bool ReplayFrame(int frame) {
    bool changed = false;
#ifdef ALICE_AUTOMATION
    static char text[sizeof(arg)];
    bool typed = false;
#endif
    while (pending(frame)) {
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
            event.motion.xrel = motion_delta(arg, &end);
            event.motion.yrel = motion_delta(end, &end);
            if (*end) Sys_Error("Invalid mouse movement at line %d", line_number);
        } else if (!strcmp(action, "wheel")) {
            event.type = SDL_EVENT_MOUSE_WHEEL;
            event.wheel.y = strtof(arg, &end);
            if (!strcmp(end, " flipped")) event.wheel.direction = SDL_MOUSEWHEEL_FLIPPED;
            else if (*end) Sys_Error("Invalid wheel direction at line %d", line_number);
            if (!isfinite(event.wheel.y) || !event.wheel.y || fabsf(event.wheel.y) > 256)
                Sys_Error("Invalid wheel movement at line %d", line_number);
        } else if (!strcmp(action, "press") || !strcmp(action, "release")) {
            bool down = !strcmp(action, "press");
            event.type = down ? SDL_EVENT_MOUSE_BUTTON_DOWN : SDL_EVENT_MOUSE_BUTTON_UP;
            event.button.button = (Uint8)number(arg, &end, 1, 5);
            event.button.down = down;
            if (*end) Sys_Error("Invalid mouse button at line %d", line_number);
#ifdef ALICE_AUTOMATION
        } else if (!strcmp(action, "focus") && !driving) {
            if (!strcmp(arg, "lost")) event.type = SDL_EVENT_WINDOW_FOCUS_LOST;
            else if (!strcmp(arg, "gained")) event.type = SDL_EVENT_WINDOW_FOCUS_GAINED;
            else Sys_Error("Invalid focus event at line %d", line_number);
        } else if (!strcmp(action, "text") && !driving) {
            // Keep the payload alive until the queue is drained. Live
            // input rehearsals deliberately exclude console commands.
            if (typed) Sys_Error("Only one text event per frame");
            typed = true;
            SDL_strlcpy(text, arg, sizeof(text));
            event.type = SDL_EVENT_TEXT_INPUT;
            event.text.text = text;
        } else if (!strcmp(action, "pad")) {
            if (!hidden) Sys_Error("Virtual controllers need --hidden");
            VirtualPad(arg);
        } else if (!strcmp(action, "sample") && !strcmp(arg, "models")) {
            sample_models = true;
#endif
        } else if (!strcmp(action, "capture")) {
            CaptureNextFrame(arg);
        } else if (!strcmp(action, "cmd")) {
            Cbuf_AddText(arg);
            Cbuf_AddText("\n");
        } else if (strcmp(action, "sample")) {
            Sys_Error("Unknown input action at line %d", line_number);
        }
        if (event.type && !SDL_PushEvent(&event)) Sys_Error("SDL input queue: %s", SDL_GetError());
        if (file) next_action();
    }
#ifdef ALICE_AUTOMATION
    if (driving || file) return true; // report every frame, including idle frames
#endif
    return changed;
}

// Keep the network recording check independent of rendered frame sampling.
// One frame can consume several messages, including a map change.
void NativeDemoPacket(int state) {
    if (!clc.demoplaying || frames_left < 1) return;
    if (state) {
        printf("DEMO state %d %s\n", clc.serverMessageSequence, cl.mapname);
    } else {
        printf("DEMO snap %d %d %d %d %d\n", cl.snap.messageNum, cl.snap.serverTime,
               cl.snap.serverTimeResidual, cl.snap.deltaNum, cl.snap.snapFlags);
    }
}
