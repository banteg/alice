// Drive the staged renderer, collision and client mark paths without retail data.
#include "cm_local.h"
#include "server.h"
#include "client.h"
#include "tr_local.h"
#include "cg_local.h"

#define CHECK(expr) do { if (!(expr)) { \
    fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #expr); exit(1); \
} } while (0)

trGlobals_t tr;
clipMap_t cm;
clientActive_t cl;
clientConnection_t clc;
refexport_t re;
clientGameExport_t *cge;
clientGameImport_t cgi;
cg_t cg;
centity_t cg_entities[MAX_GENTITIES];
cvar_t *cg_addMarks;
static gentity_t mover;
static cmodel_t model;
static mnode_t leaf;
static int draws;
static polyVert_t first;

void Com_Printf(const char *format, ...) { (void)format; }
qboolean CG_LightStyleColor(int style, int realtime, float color[4], qboolean clamp) {
    abort(); // No animated lights in these fixtures.
}
int SV_AreaEntities(const vec3_t mins, const vec3_t maxs, int *list, int limit) {
    CHECK(!clc.demoplaying && limit > 0);
    list[0] = mover.s.number;
    return mover.bmodel ? 1 : 0;
}
gentity_t *SV_GentityNum(int index) {
    CHECK(index == mover.s.number);
    return &mover;
}
clipHandle_t SV_ClipHandleForEntity(const gentity_t *ent) { return ent->s.modelindex; }
int CM_NumInlineModels(void) { return 2; }
clipHandle_t CM_InlineModel(int index) { return index; }
cmodel_t *CM_ClipHandleToModel(clipHandle_t handle) {
    CHECK(handle == 1);
    return &model;
}
void CG_GetInterpState(int index, vec3_t origin, vec3_t angles) {
    CHECK(index == mover.s.number);
    VectorCopy(cg_entities[index].lerpOrigin, origin);
    VectorCopy(cg_entities[index].lerpAngles, angles);
}

static const vec3_t square[] = {{-10,-10,0}, {-10,10,0}, {10,10,0}, {10,-10,0}};
static const vec3_t down = {0,0,-32};
static vec3_t points[1024];
static markFragment_t fragments[128];

static int project(void) {
    return CM_MarkFragments(4, square, down, 1024, points[0], 128, fragments);
}

// The fixture polygons tile the XY plane. Gaps or truncated rows lose area.
static void checkArea(int count, float expected) {
    CHECK(project() == count);
    float area = 0;
    for (int i = 0; i < count; ++i) {
        const markFragment_t *f = &fragments[i];
        CHECK(f->entityNum == ENTITYNUM_WORLD);
        const vec3_t *p = &points[f->firstPoint];
        float twiceArea = 0;
        for (int j = 0; j < f->numPoints; ++j) {
            int k = (j + 1) % f->numPoints;
            twiceArea += p[j][0] * p[k][1] - p[j][1] * p[k][0];
        }
        area += fabsf(twiceArea) * 0.5f;
    }
    CHECK(fabsf(area - expected) < 0.01f);
}

static void surfaces(void) {
    static shader_t shader;
    msurface_t faces[2] = {0};
    msurface_t *list[] = {faces, faces + 1};
    leaf.firstmarksurface = list;
    leaf.nummarksurfaces = 2;
    // The inclined face used to start 1.2 units away from the flat face.
    for (int i = 0; i < 2; ++i) {
        const int indices[] = {0,1,2, 0,2,3};
        int offset = sizeof(srfSurfaceFace_t) + 3 * VERTEXSIZE * sizeof(float);
        srfSurfaceFace_t *f = calloc(1, offset + sizeof(indices));
        f->surfaceType = SF_FACE;
        f->numPoints = 4;
        f->numIndices = 6;
        f->ofsIndices = offset;
        memcpy((byte *)f + offset, indices, sizeof(indices));
        for (int j = 0; j < 4; ++j) {
            float x = j < 2 ? 0 : (i ? 16 : -16);
            VectorSet(f->points[j], x, (j == 1 || j == 2) ? 16 : -16, i ? -0.75f*x : 0);
        }
        VectorSet(f->plane.normal, i ? 0.6f : 0, 0, i ? 0.8f : 1);
        f->plane.type = PLANE_NON_AXIAL;
        faces[i].shader = &shader;
        faces[i].data = (surfaceType_t *)f;
    }
    checkArea(4, 400);
    shader.surfaceFlags = SURF_SKY;
    CHECK(project() == 0);
    shader.surfaceFlags = 0;
    free(faces[0].data);
    free(faces[1].data);

    // 242 triangles exceed 128 fragments. Even merged, 121 quads need 484 points.
    srfGridMesh_t *grid = calloc(1, sizeof(*grid) + 143 * sizeof(drawVert_t));
    grid->surfaceType = SF_GRID;
    grid->width = grid->height = 12;
    for (int i = 0; i < 144; ++i) {
        float x = (i % 12) - 5.5f;
        VectorSet(grid->verts[i].xyz, x, (i / 12) - 5.5f, -0.035f*x*x);
        VectorSet(grid->verts[i].normal, 0.07f*x, 0, 1);
        VectorNormalize(grid->verts[i].normal);
    }
    leaf.nummarksurfaces = 1;
    faces[0].data = (surfaceType_t *)grid;
    checkArea(121, 121);
    vec3_t origin = {0}, up = {0,0,1};
    CG_ImpactMark(1, origin, up, 0, 1,1,1,1, qfalse, 10, qtrue, -1, qfalse, 0);
    CHECK(draws == 121);
    grid->verts[0].xyz[2] += 1; // The twisted corner must still use two triangles.
    checkArea(122, 121);
    free(grid);
    leaf.nummarksurfaces = 0;
    leaf.firstmarksurface = NULL;
}

static void draw(qhandle_t shader, int count, const polyVert_t *verts, int flags) {
    CHECK(flags == RF_DUALENTITY && count == 4);
    first = verts[0];
    ++draws;
}

static void movers(void) {
    cplane_t plane = {.normal = {0,0,1}};
    cbrushside_t side = {.plane = &plane};
    cbrush_t brush = {.numsides = 1, .sides = &side};
    int index = 0;
    model.leaf.firstLeafBrush = &index;
    model.leaf.numLeafBrushes = 1;
    cm.brushes = &brush;
    mover.s.number = 7;
    mover.s.modelindex = 1;
    mover.s.solid = SOLID_BMODEL;
    mover.bmodel = qtrue;
    mover.contents = CONTENTS_SOLID;
    mover.svflags = SVF_NOCLIENT;
    CHECK(project() == 0);
    mover.svflags = 0;
    mover.s.renderfx = RF_DONTDRAW;
    CHECK(project() == 0);
    mover.s.renderfx = 0;
    CHECK(project() == 1 && fragments[0].entityNum == 7);

    clc.demoplaying = qtrue;
    cl.snap.numEntities = 1;
    cl.parseEntities[0] = mover.s;
    CHECK(project() == 1 && fragments[0].entityNum == 7);
    cl.parseEntities[0].renderfx = RF_DONTDRAW;
    CHECK(project() == 0);
    clc.demoplaying = qfalse;

    centity_t *door = &cg_entities[7];
    door->currentValid = qtrue;
    door->currentState = mover.s;
    vec3_t origin = {0}, up = {0,0,1};
    for (int permanent = 0; permanent <= 1; ++permanent) {
        CG_InitMarkPolys();
        VectorSet(door->lerpOrigin, 5, 0, 0);
        VectorSet(door->lerpAngles, 0, 0, 0);
        draws = 0;
        CG_ImpactMark(1, origin, up, 15, 1,1,1,1, qfalse, 10, qfalse, -1, qfalse, permanent);
        CG_AddMarks();
        CHECK(draws == 1);
        polyVert_t before = first;
        VectorSet(door->lerpOrigin, 10, 3, 8);
        door->lerpAngles[YAW] = 90;
        CG_AddMarks();
        CHECK(draws == 2);
        CHECK(fabsf(first.xyz[0] - (10 - before.xyz[1])) < 0.001f);
        CHECK(fabsf(first.xyz[1] - (3 + before.xyz[0] - 5)) < 0.001f);
        CHECK(fabsf(first.xyz[2] - (8 + before.xyz[2])) < 0.001f);
        CHECK(!memcmp(first.st, before.st, sizeof(first.st)));
        door->currentState.renderfx = RF_DONTDRAW;
        CG_AddMarks();
        door->currentState.renderfx = 0;
        door->currentValid = qfalse;
        CG_AddMarks();
        door->currentValid = qtrue;
        door->currentState.modelindex = 2;
        CG_AddMarks();
        CHECK(draws == 2);
        door->currentState.modelindex = 1;

        // Fill a whole pool at time zero, then try to add one more mark.
        CG_InitMarkPolys();
        draws = 0;
        for (int i = 0; i <= MAX_MARK_POLYS; ++i)
            CG_ImpactMark(1, origin, up, 0, 1,1,1,1, qfalse, 10, qfalse, -1, qfalse, permanent);
        CG_AddMarks();
        CHECK(draws == (permanent ? MAX_MARK_POLYS : 1));
    }
}

int main(void) {
    static world_t world;
    static cvar_t enabled = {.integer = 1};
    static clientGameExport_t exports;
    tr.world = &world;
    world.nodes = &leaf;
    re.MarkFragments = R_MarkFragments;
    exports.CG_GetInterpState = CG_GetInterpState;
    cge = &exports;
    cgi.CM_MarkFragments = CM_MarkFragments;
    cgi.R_AddPolyToScene = draw;
    cg_addMarks = &enabled;
    surfaces();
    movers();
}
