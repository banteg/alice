// Exercise the production grid splitter with small synthetic surfaces.
#include "tr_local.h"
#include "face_seams.inc"

#define CHECK(expr) do { if (!(expr)) { \
    fprintf(stderr, "%s:%d: %s\n", __FILE__, __LINE__, #expr); exit(1); \
} } while (0)

refimport_t ri;
static int blocks;

static void *allocate(int bytes) {
    void *ptr = calloc(1, bytes);
    CHECK(ptr);
    ++blocks;
    return ptr;
}

static void release(void *ptr) {
    CHECK(ptr && blocks > 0);
    free(ptr);
    --blocks;
}

static void dispose(msurface_t *s) {
    srfGridMesh_t *g = (srfGridMesh_t *)s->data;
    release(g->widthLodError);
    release(g->heightLodError);
    release(g);
}

static drawVert_t *point(srfGridMesh_t *grid, int side, int along, int inward) {
    int across = side & 1 ? 1 - inward : inward;
    return side < 2 ? &grid->verts[across * grid->width + along]
                    : &grid->verts[along * grid->width + across];
}

// The fine boundary has a peak above the coarse edge. The coarse material
// uses different UVs, lighting and vertex colors from the fine material.
static srfGridMesh_t *mesh(msurface_t *s, int side, int count, int reverse) {
    int fine = count == 3;
    srfGridMesh_t *g = allocate(sizeof(*g) + (2 * count - 1) * sizeof(drawVert_t));
    s->data = &g->surfaceType;
    g->surfaceType = SF_GRID;
    g->width = side < 2 ? count : 2;
    g->height = side < 2 ? 2 : count;
    g->widthLodError = allocate(g->width * sizeof(float));
    g->heightLodError = allocate(g->height * sizeof(float));
    g->lodRadius = 12;
    g->lodOrigin[2] = 1;
    for (int i = 0; i < count; ++i) {
        (side < 2 ? g->widthLodError : g->heightLodError)[i] = fine ? .25f : (float)i;
        for (int j = 0; j < 2; ++j) {
            drawVert_t *p = point(g, side, i, j);
            p->xyz[0] = (reverse ? count - i - 1 : i) * (fine ? 4 : 8);
            p->xyz[1] = j * (fine ? -8 : 8);
            p->xyz[2] = fine && i == 1 ? 3 : 0;
            p->st[0] = fine ? 12 : i;
            p->lightmap[1] = fine ? 42 : 4 + i;
            p->color[0] = fine ? 1 : 100 + i;
        }
    }
    return g;
}

static void match(int a, int b, int reverse) {
    msurface_t surfaces[2] = {0};
    srfGridMesh_t *fine = mesh(surfaces, a, 3, reverse);
    mesh(surfaces + 1, b, 2, 0);
    CHECK(R_StitchPatches(surfaces, 2) == 1);
    CHECK(R_StitchPatches(surfaces, 2) == 0);
    CHECK(surfaces[0].data == &fine->surfaceType);
    srfGridMesh_t *g = (srfGridMesh_t *)surfaces[1].data;
    CHECK(g->width == (b < 2 ? 3 : 2) && g->height == (b < 2 ? 2 : 3));
    CHECK(g->meshBounds[1][2] == 3 && g->lodRadius == 12 && g->lodOrigin[2] == 1);
    float *errors = b < 2 ? g->widthLodError : g->heightLodError;
    CHECK(errors[0] == 0 && errors[1] == .25f && errors[2] == 1);
    drawVert_t *mid = point(g, b, 1, 0);
    CHECK(VectorCompare(mid->xyz, point(fine, a, 1, 0)->xyz));
    CHECK(point(g, b, 1, 1)->xyz[2] == 0);
    CHECK(mid->st[0] == .5f && mid->lightmap[1] == 4.5f && mid->color[0] == 100);
    CHECK(fabs(VectorLength(mid->normal) - 1.0f) < .001f);
    dispose(surfaces);
    dispose(surfaces + 1);
    CHECK(!blocks);
}

static void both_edges(void) {
    msurface_t surfaces[3] = {0};
    mesh(surfaces, 0, 3, 0);
    mesh(surfaces + 1, 2, 2, 0);
    srfGridMesh_t *farther = mesh(surfaces + 2, 1, 3, 1);
    for (int i = 0; i < 6; ++i) {
        drawVert_t *v = &farther->verts[i];
        v->xyz[1] = 8 - v->xyz[1];
        v->xyz[2] *= -2;
    }
    CHECK(R_StitchPatches(surfaces, 3) == 1);
    srfGridMesh_t *g = (srfGridMesh_t *)surfaces[1].data;
    CHECK(point(g, 2, 1, 0)->xyz[2] == 3);
    CHECK(point(g, 2, 1, 1)->xyz[2] == -6);
    CHECK(g->meshBounds[0][2] == -6 && g->meshBounds[1][2] == 3);
    for (int i = 0; i < 3; ++i) dispose(surfaces + i);
    CHECK(!blocks);
}

static void separate(void) {
    msurface_t surfaces[2] = {0};
    srfGridMesh_t *a = mesh(surfaces, 0, 3, 0);
    srfGridMesh_t *b = mesh(surfaces + 1, 0, 2, 0);
    CHECK(!R_StitchPatches(surfaces, 1));
    b->lodOrigin[1] = 1;
    CHECK(!R_StitchPatches(surfaces, 2));
    b->lodOrigin[1] = 0;
    b->lodRadius += 1;
    CHECK(!R_StitchPatches(surfaces, 2));
    b->lodRadius = a->lodRadius;
    b->verts[0].xyz[0] += .125f;
    CHECK(!R_StitchPatches(surfaces, 2));
    dispose(surfaces + 1);
    mesh(surfaces + 1, 0, MAX_GRID_SIZE, 0);
    CHECK(!R_StitchPatches(surfaces, 2));
    dispose(surfaces);
    dispose(surfaces + 1);
    CHECK(!blocks);
}

static srfSurfaceFace_t *face(msurface_t *s, int count, const float xy[][2]) {
    static const int indices[] = {0, 1, 2, 0, 2, 3};
    int offset = offsetof(srfSurfaceFace_t, points) + count * VERTEXSIZE * sizeof(float);
    srfSurfaceFace_t *f = allocate(offset + sizeof(indices));
    s->data = &f->surfaceType;
    f->surfaceType = SF_FACE;
    f->numPoints = count;
    f->numIndices = 3 * (count - 2);
    f->ofsIndices = offset;
    f->plane.normal[2] = 1;
    for (int i = 0; i < count; ++i) {
        f->points[i][0] = xy[i][0];
        f->points[i][1] = xy[i][1];
        f->points[i][3] = 10 + i;
    }
    memcpy((byte *)f + offset, indices, sizeof(indices));
    return f;
}

static void faces(void) {
    const float upper[][2] = {{0, 0}, {4, 0}, {4, 4}, {0, 4}};
    const float lower[][2] = {{4, -.125f}, {0, -.125f}, {0, -4}, {4, -4}};
    const float bridge[][2] = {{0, 0}, {0, -.125f}, {.8f, -1}, {1, 1}};
    const float fold[][2] = {{0, 0}, {-1, -.0625f}, {1, -.0625f}};
    msurface_t surfaces[3] = {0};
    srfSurfaceFace_t *a = face(surfaces, 4, upper);
    srfSurfaceFace_t *b = face(surfaces + 1, 4, lower);
    CHECK(!JoinFaceEdges(surfaces, 1));
    b->plane.normal[2] = -1;
    CHECK(!JoinFaceEdges(surfaces, 2));
    b->plane.normal[2] = 1;
    b->points[0][0] += .25f;
    CHECK(!JoinFaceEdges(surfaces, 2)); // Only one endpoint matches.
    b->points[0][0] -= .25f;
    srfSurfaceFace_t *c = face(surfaces + 2, 4, bridge);
    CHECK(JoinFaceEdges(surfaces, 3) == 3);
    CHECK(!JoinFaceEdges(surfaces, 3));
    CHECK(VectorCompare(a->points[0], b->points[1]) && VectorCompare(a->points[1], b->points[0]));
    CHECK(a->points[0][3] == 10 && b->points[1][3] == 11);
    CHECK(c->numIndices == 3 && VectorCompare(a->points[0], c->points[0]));
    int *idx = (int *)((byte *)c + c->ofsIndices);
    CHECK(idx[0] == 0 && idx[1] == 2 && idx[2] == 3);
    release(c);
    // Reject moving a corner that would remove or reverse another face.
    for (int i = 0; i < 2; ++i) {
        a->points[0][1] = 0;
        c = face(surfaces + 2, 3, i ? fold : bridge);
        CHECK(!JoinFaceEdges(surfaces, 3));
        CHECK(c->numIndices == 3 && a->points[0][1] == 0);
        release(c);
    }
    release(a);
    release(b);
    CHECK(!blocks);
}

int main(void) {
    ri.Hunk_Alloc = ri.Malloc = allocate;
    ri.Free = release;
    for (int a = 0; a < 4; ++a)
        for (int b = 0; b < 4; ++b)
            for (int reverse = 0; reverse < 2; ++reverse)
                match(a, b, reverse);
    both_edges();
    separate();
    faces();
    return 0;
}
