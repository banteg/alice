// Compile with the Win32 profile. Read the array from the resulting COFF .data.
#include <stddef.h>
#include "q_shared.h"
#include "bg_public.h"

#define P(field) offsetof(playerState_t, field)
#define M(field) offsetof(pmove_t, field)
#define T(field) offsetof(trace_t, field)
unsigned long layout[] = {
    sizeof(playerState_t), sizeof(pmove_t), sizeof(trace_t),
    P(commandTime), P(pm_type), P(origin), P(velocity), P(gravity), P(speed),
    P(groundEntityNum), P(walking), P(viewheight), P(stats),
    M(ps), M(cmd.serverTime), M(cmd.forwardmove), M(cmd.rightmove),
    M(tracemask), M(waterlevel), M(trace), M(pointcontents),
    T(allsolid), T(startsolid), T(fraction), T(endpos), T(plane.normal),
    T(plane.type), T(contents), T(entityNum),
    MASK_PLAYERSOLID, ENTITYNUM_NONE, ENTITYNUM_WORLD, CONTENTS_WATER,
    DEFAULT_VIEWHEIGHT, DEFAULT_GRAVITY,
    P(pm_flags), P(pm_time), P(groundPlane), P(feetfalling), P(falldir),
    M(numtouch), M(moveresult), M(stepped),
    PM_NORMAL, PM_NOCLIP, PM_DEAD, CONTENTS_SOLID
};
