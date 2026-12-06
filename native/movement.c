// Deterministic host for recovered Pmove. The fixture world has a floor at z=0.
#include "q_shared.h"
#include "bg_public.h"

static int traces, queries, flooded;
static unsigned order;

void Com_Printf(const char *format, ...) {
    va_list args;
    va_start(args, format);
    vfprintf(stderr, format, args);
    va_end(args);
}

static int contents(const vec3_t point, int pass) {
    (void)pass;
    ++queries;
    order = (order ^ 1u) * 16777619u;
    return flooded && point[2] < 128 ? CONTENTS_WATER : 0;
}

static void trace_floor(trace_t *hit, const vec3_t start, const vec3_t mins,
                        const vec3_t maxs, const vec3_t end, int pass,
                        int mask, qboolean cylinder) {
    (void)maxs;
    (void)pass;
    (void)cylinder;
    ++traces;
    order = (order ^ 2u) * 16777619u;
    memset(hit, 0, sizeof(*hit));
    hit->fraction = 1;
    hit->entityNum = ENTITYNUM_NONE;
    float a = start[2] + (mins ? mins[2] : 0);
    float b = end[2] + (mins ? mins[2] : 0);
    if ((mask & CONTENTS_SOLID) && (a < 0 || b < 0)) {
        hit->startsolid = a < 0;
        hit->allsolid = a < 0 && b < 0;
        hit->fraction = a < 0 ? 0 : a / (a - b);
        hit->plane.normal[2] = 1;
        hit->plane.type = 2;
        hit->contents = CONTENTS_SOLID;
        hit->entityNum = ENTITYNUM_WORLD;
    }
    for (int i = 0; i < 3; ++i)
        hit->endpos[i] = start[i] + hit->fraction * (end[i] - start[i]);
    // Roundoff in interpolation must not put the next sweep inside the floor.
    if (hit->fraction < 1 && !hit->startsolid)
        hit->endpos[2] = mins ? -mins[2] : 0;
}

static pmove_t setup(playerState_t *state, int mode, float height, int water) {
    memset(state, 0, sizeof(*state));
    state->gravity = DEFAULT_GRAVITY;
    state->speed = 320;
    state->pm_type = mode;
    state->origin[2] = height;
    state->groundEntityNum = ENTITYNUM_NONE;
    state->stats[STAT_HEALTH] = 100;
    state->viewheight = DEFAULT_VIEWHEIGHT;
    traces = queries = 0;
    order = 2166136261u;
    flooded = water;
    pmove_t move = {0};
    move.ps = state;
    move.trace = trace_floor;
    move.pointcontents = contents;
    move.tracemask = MASK_PLAYERSOLID;
    return move;
}

static void tick(pmove_t *move, int time, int forward) {
    move->cmd.serverTime = time;
    move->cmd.forwardmove = forward;
    Pmove(move);
}

static void report(const char *name, const pmove_t *move) {
    const playerState_t *p = move->ps;
    printf("%s\t%d\t%.9g\t%.9g\t%.9g\t%.9g\t%.9g\t%.9g\t%d\t%d\t%d\t%u\t%d\t%d\n",
           name, p->commandTime, p->origin[0], p->origin[1], p->origin[2],
           p->velocity[0], p->velocity[1], p->velocity[2],
           move->waterlevel, traces, queries, order, p->walking, p->groundEntityNum);
}

#define CHECK(test) do { if (!(test)) { \
    fprintf(stderr, "movement check failed at line %d: %s\n", __LINE__, #test); \
    return 1; } } while (0)

int main(void) {
    puts("case\tms\tx\ty\tz\tvx\tvy\tvz\twater\ttraces\tqueries\torder\twalking\tground");
    playerState_t ps, split;
    pmove_t move = setup(&ps, PM_NOCLIP, 0, 0);
    tick(&move, 100, 127);
    report("noclip", &move);
    CHECK(ps.origin[0] > 0 && ps.origin[2] == 0 && !traces && !queries);
    pmove_t next = setup(&split, PM_NOCLIP, 0, 0);
    tick(&next, 50, 127);
    tick(&next, 100, 127);
    CHECK(split.commandTime == 100 && VectorCompare(ps.origin, split.origin));
    CHECK(VectorCompare(ps.velocity, split.velocity));
    tick(&next, 90, 0);
    CHECK(split.commandTime == 100 && VectorCompare(ps.origin, split.origin));

    move = setup(&ps, PM_NORMAL, 0, 0);
    tick(&move, 200, 127);
    report("walk", &move);
    // OVERCLIP leaves a small positive separation on a flat surface.
    CHECK(ps.walking && ps.origin[0] > 0 && traces && queries);
    CHECK(ps.origin[2] >= 0 && ps.origin[2] < 0.01f);
    move = setup(&ps, PM_NORMAL, 96, 0);
    tick(&move, 100, 0);
    report("fall", &move);
    CHECK(ps.origin[2] < 96 && ps.origin[2] > 0 && ps.velocity[2] < 0);
    tick(&move, 750, 0);
    report("land", &move);
    CHECK(ps.walking && ps.groundEntityNum == ENTITYNUM_WORLD && ps.origin[2] == 0);

    move = setup(&ps, PM_NORMAL, 32, 1);
    move.cmd.rightmove = 37;
    tick(&move, 150, 91);
    report("swim", &move);
    CHECK(move.waterlevel == 3 && ps.origin[0] > 0 && ps.origin[1] != 0);
    return 0;
}
