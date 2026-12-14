// Exercise the same staged Pmove and vector math as the game on small collision fixtures.
#include "q_shared.h"
#include "bg_public.h"

enum terrain { FLOOR, POOL, BANK, PLATFORM, LEDGE, CURB };
static enum terrain world;
static int traces, queries;

// Both alternatives survive as separate functions in the original modules.
// Neither is called from the normal walking path.
extern void PM_StepMove(void);
extern qboolean PM_FakkSlideMove(void);

void Com_Printf(const char *format, ...) {
    va_list args;
    va_start(args, format);
    vfprintf(stderr, format, args);
    va_end(args);
}

static int contents(const vec3_t point, int pass) {
    (void)pass;
    ++queries;
    if (world == BANK && point[0] >= 80 && point[2] < 128)
        return CONTENTS_SOLID;
    return (world == POOL || world == BANK) && point[2] < 128 ? CONTENTS_WATER : 0;
}

// Intersect the sweep with the region below top and, optionally, one side
// of a vertical face. Positive distances are outside. Touching is not inside.
static void clip(trace_t *hit, const vec3_t start, const vec3_t end, float top,
                 int side, float face, int entity) {
    float enter = 0, leave = 1;
    int axis = 2, inside = 1, stays = 1;
    for (int i = 2; i >= 0; i -= 2) {
        if (i == 0 && !side)
            break;
        float normal = i == 2 ? 1 : side, bound = i == 2 ? top : face;
        float a = (start[i] - bound) * normal;
        float b = (end[i] - bound) * normal;
        if (a >= 0 && b >= 0)
            return;
        if (a >= 0) {
            inside = 0;
            float t = a / (a - b);
            if (t >= enter) {
                enter = t;
                axis = i;
            }
        } else if (b >= 0) {
            stays = 0;
            float t = a / (a - b);
            if (t < leave)
                leave = t;
        }
    }
    if (enter >= leave || enter >= hit->fraction)
        return;
    hit->startsolid = inside;
    hit->allsolid = inside && stays;
    hit->fraction = enter;
    VectorClear(hit->plane.normal);
    hit->plane.normal[axis] = axis == 2 ? 1 : side;
    hit->plane.type = axis == 0 && side < 0 ? 3 : axis;
    hit->contents = CONTENTS_SOLID;
    hit->entityNum = entity;
    for (int i = 0; i < 3; ++i)
        hit->endpos[i] = start[i] + enter * (end[i] - start[i]);
    // Do not let interpolation round the next sweep into the obstacle.
    if (!inside)
        hit->endpos[axis] = axis == 2 ? top : face;
}

static void trace_world(trace_t *hit, const vec3_t start, const vec3_t mins,
                        const vec3_t maxs, const vec3_t end, int pass,
                        int mask, qboolean cylinder) {
    (void)pass;
    (void)cylinder;
    ++traces;
    memset(hit, 0, sizeof(*hit));
    hit->fraction = 1;
    hit->entityNum = ENTITYNUM_NONE;
    VectorCopy(end, hit->endpos);
    if (!(mask & CONTENTS_SOLID))
        return;
    float low = mins ? mins[2] : 0;
    clip(hit, start, end, -low, world == LEDGE, mins ? -mins[0] : 0,
         world == PLATFORM ? 7 : ENTITYNUM_WORLD);
    if (world == CURB || world == BANK)
        clip(hit, start, end, (world == CURB ? 16 : 128) - low, -1,
             (world == CURB ? 24 : 80) - (maxs ? maxs[0] : 0), ENTITYNUM_WORLD);
}

static pmove_t setup(playerState_t *state, int mode, float height, enum terrain terrain) {
    memset(state, 0, sizeof(*state));
    state->gravity = DEFAULT_GRAVITY;
    state->speed = 320;
    state->pm_type = mode;
    state->origin[2] = height;
    state->groundEntityNum = ENTITYNUM_NONE;
    state->stats[STAT_HEALTH] = 100;
    state->viewheight = DEFAULT_VIEWHEIGHT;
    traces = queries = 0;
    world = terrain;
    pmove_t move = {0};
    move.ps = state;
    move.trace = trace_world;
    move.pointcontents = contents;
    move.tracemask = MASK_PLAYERSOLID;
    return move;
}

static void tick(pmove_t *move, int time, int forward) {
    move->cmd.serverTime = time;
    move->cmd.forwardmove = forward;
    Pmove(move);
}

#define CHECK(test) do { if (!(test)) { \
    fprintf(stderr, "movement check failed at line %d: %s\n", __LINE__, #test); \
    return 1; } } while (0)

int main(void) {
    playerState_t ps, split;
    pmove_t move = setup(&ps, PM_NOCLIP, 0, FLOOR);
    tick(&move, 100, 127);
    CHECK(ps.origin[0] > 0 && ps.origin[2] == 0 && !traces && !queries);
    pmove_t next = setup(&split, PM_NOCLIP, 0, FLOOR);
    tick(&next, 50, 127);
    tick(&next, 100, 127);
    CHECK(split.commandTime == 100 && VectorCompare(ps.origin, split.origin));
    CHECK(VectorCompare(ps.velocity, split.velocity));
    tick(&next, 90, 0);
    CHECK(split.commandTime == 100 && VectorCompare(ps.origin, split.origin));

    move = setup(&ps, PM_NORMAL, 0, FLOOR);
    tick(&move, 200, 127);
    // OVERCLIP leaves a small positive separation on a flat surface.
    CHECK(ps.walking && ps.origin[0] > 0 && traces && queries);
    CHECK(ps.origin[2] >= 0 && ps.origin[2] < 0.01f);
    move = setup(&ps, PM_NORMAL, 96, FLOOR);
    tick(&move, 100, 0);
    CHECK(ps.origin[2] < 96 && ps.origin[2] > 0 && ps.velocity[2] < 0);
    tick(&move, 750, 0);
    CHECK(ps.walking && ps.groundEntityNum == ENTITYNUM_WORLD && ps.origin[2] == 0);

    move = setup(&ps, PM_NORMAL, 32, POOL);
    move.cmd.rightmove = 37;
    tick(&move, 150, 91);
    CHECK(move.waterlevel == 3 && ps.origin[0] > 0 && ps.origin[1] != 0);

    move = setup(&ps, PM_NORMAL, 76, BANK);
    tick(&move, 50, 127);
    CHECK((ps.pm_flags & PMF_TIME_WATERJUMP) && ps.pm_time && ps.velocity[2] > 0);
    tick(&move, 450, 127);
    CHECK(!(ps.pm_flags & PMF_TIME_WATERJUMP) && !ps.pm_time && ps.velocity[2] < 0);

    move = setup(&ps, PM_DEAD, 0, FLOOR);
    ps.stats[STAT_HEALTH] = 0;
    ps.velocity[0] = 180;
    tick(&move, 50, 127);
    CHECK(!move.cmd.forwardmove && ps.velocity[0] > 0 && ps.velocity[0] < 160);

    move = setup(&ps, PM_NORMAL, -3, PLATFORM);
    tick(&move, 10, 0);
    CHECK(ps.origin[2] == 0 && ps.groundEntityNum == 7 && move.numtouch == 1 && traces > 6);

    move = setup(&ps, PM_NORMAL, 0, LEDGE);
    ps.origin[0] = 14;
    tick(&move, 50, 0);
    CHECK(ps.feetfalling && !ps.walking && ps.origin[0] > 15);

    move = setup(&ps, PM_NORMAL, 0, CURB);
    tick(&move, 100, 127);
    CHECK(move.stepped && ps.origin[2] >= 16 && ps.origin[0] > 9);

    move = setup(&ps, PM_NORMAL, 0, FLOOR);
    Pmove_GroundTrace(&move);
    CHECK(ps.walking && !ps.commandTime && traces == 1);

    move = setup(&ps, PM_NORMAL, 0, CURB);
    tick(&move, 50, 0);
    VectorSet(ps.velocity, 320, 80, 0);
    PM_StepMove();
    CHECK(move.stepped && ps.origin[2] == 16 && ps.origin[0] > 9);

    move = setup(&ps, PM_NORMAL, 0, CURB);
    tick(&move, 50, 0);
    VectorSet(ps.velocity, 320, 80, 0);
    qboolean clipped = PM_FakkSlideMove();
    CHECK(clipped && ps.origin[0] <= 9 && ps.origin[1] > 0 && !move.stepped);
    return 0;
}
