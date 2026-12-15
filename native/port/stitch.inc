// Part of tr_curve.c. Join T-junctions in the render mesh at map load.
// The collision patches, BSP and source control points are independent.

static int SamePoint(const vec3_t a, const vec3_t b) {
    return fabs(a[0] - b[0]) <= .1 && fabs(a[1] - b[1]) <= .1 && fabs(a[2] - b[2]) <= .1;
}

int R_GridEdgeMerged(drawVert_t *first, int stride, int count) {
    for (int i = 1; i < count - 1; ++i)
        for (int j = i + 1; j < count - 1; ++j)
            if (SamePoint(first[i * stride].xyz, first[j * stride].xyz)) return qtrue;
    return qfalse;
}

typedef struct {
    drawVert_t *first;
    float *error;
    int stride, count;
} patchEdge_t;

// Top, bottom, left and right. A stride of one means a horizontal edge.
static patchEdge_t GridEdge(srfGridMesh_t *g, int side) {
    int offset = side & 1;
    if (side < 2) {
        offset *= (g->height - 1) * g->width;
        return (patchEdge_t){g->verts + offset, g->widthLodError, 1, g->width};
    }
    offset *= g->width - 1;
    return (patchEdge_t){g->verts + offset, g->heightLodError, g->width, g->height};
}

// Split one strip, keeping the coarse side's own texture, lightmap and
// color samples. Snap both ends to their neighbors when both have a midpoint.
static srfGridMesh_t *SplitGrid(srfGridMesh_t *g, int side, int at,
                                const vec3_t xyz, const float *opposite, float error) {
    drawVert_t ctrl[MAX_GRID_SIZE][MAX_GRID_SIZE];
    float errors[2][MAX_GRID_SIZE];
    int rows = side >= 2;
    int width = g->width + !rows, height = g->height + rows;
    int last = (rows ? width : height) - 1;
    int boundary = (side & 1) ? last : 0;
    for (int i = 0; i < 2; ++i) {
        float *old = i ? g->heightLodError : g->widthLodError;
        for (int j = 0; j < (i ? height : width); ++j) {
            if (i == rows && j == at) errors[i][j] = error;
            else errors[i][j] = old[j - (i == rows && j > at)];
        }
    }
    for (int y = 0; y < height; ++y) {
        for (int x = 0; x < width; ++x) {
            int u = x - (!rows && x > at);
            int v = y - (rows && y > at);
            drawVert_t *p = g->verts + v * g->width + u;
            if ((rows ? y : x) == at) {
                LerpDrawVert(p - (rows ? g->width : 1), p, &ctrl[y][x]);
                int across = rows ? x : y;
                if (across == boundary) VectorCopy(xyz, ctrl[y][x].xyz);
                if (opposite && across == last - boundary) VectorCopy(opposite, ctrl[y][x].xyz);
            } else ctrl[y][x] = *p;
        }
    }

    srfGridMesh_t *next = CreateGrid(width, height, ctrl, errors);
    VectorCopy(g->lodOrigin, next->lodOrigin);
    next->lodRadius = g->lodRadius;
    // CL_RefStaticMalloc allocates these three renderer blocks separately.
    ri.Free(g->widthLodError);
    ri.Free(g->heightLodError);
    ri.Free(g);
    return next;
}

// Look for a neighboring edge whose two segments span this interval,
// in either orientation. A collapsed edge cannot establish a unique match.
static const float *FindMidpoint(msurface_t **group, int n, srfGridMesh_t *dest,
                                 patchEdge_t edge, int at, float *error) {
    const float *u = edge.first[(at - 1) * edge.stride].xyz;
    const float *v = edge.first[at * edge.stride].xyz;
    if (SamePoint(u, v)) return NULL;
    for (int i = 0; i < n; ++i) {
        srfGridMesh_t *fine = (srfGridMesh_t *)group[i]->data;
        if (fine == dest) continue;
        for (int side = 0; side < 4; ++side) {
            patchEdge_t a = GridEdge(fine, side);
            for (int k = 1; k + 1 < a.count; ++k) {
                drawVert_t *mid = a.first + k * a.stride;
                const float *p = mid[-a.stride].xyz, *q = mid[a.stride].xyz;
                if (!((SamePoint(p, u) && SamePoint(q, v)) ||
                      (SamePoint(p, v) && SamePoint(q, u)))) continue;
                if (SamePoint(p, mid->xyz) || SamePoint(q, mid->xyz)) continue;
                if (R_GridEdgeMerged(a.first, a.stride, a.count)) break;
                if (error) *error = a.error[k];
                return mid->xyz;
            }
        }
    }
    return NULL;
}

static int StitchGrid(msurface_t **group, int n, msurface_t *dest) {
    srfGridMesh_t *g = (srfGridMesh_t *)dest->data;
    for (int side = 0; side < 4; ++side) {
        patchEdge_t b = GridEdge(g, side);
        if (b.count >= MAX_GRID_SIZE || R_GridEdgeMerged(b.first, b.stride, b.count)) continue;
        for (int k = 1; k < b.count; ++k) {
            float error;
            const float *mid = FindMidpoint(group, n, g, b, k, &error);
            if (!mid) continue;
            patchEdge_t other = GridEdge(g, side ^ 1);
            const float *opposite = R_GridEdgeMerged(other.first, other.stride, other.count)
                ? NULL : FindMidpoint(group, n, g, other, k, NULL);
            dest->data = (surfaceType_t *)SplitGrid(g, side, k, mid, opposite, error);
            return 1;
        }
    }
    return 0;
}

static int CompareGroups(const void *left, const void *right) {
    const msurface_t *a = *(msurface_t *const *)left, *b = *(msurface_t *const *)right;
    const srfGridMesh_t *x = (const srfGridMesh_t *)a->data, *y = (const srfGridMesh_t *)b->data;
    if (x->lodRadius != y->lodRadius) return x->lodRadius < y->lodRadius ? -1 : 1;
    for (int i = 0; i < 3; ++i)
        if (x->lodOrigin[i] != y->lodOrigin[i]) return x->lodOrigin[i] < y->lodOrigin[i] ? -1 : 1;
    return (a > b) - (a < b);
}

// Never join independent movers, even if their local coordinates coincide.
int R_StitchPatches(msurface_t *surfaces, int count) {
    if (count < 2) return 0;
    int n = 0, splits = 0;
    msurface_t **list = ri.Malloc(count * sizeof(*list));
    for (int i = 0; i < count; ++i)
        if (*surfaces[i].data == SF_GRID) list[n++] = &surfaces[i];
    qsort(list, n, sizeof(*list), CompareGroups);
    for (int first = 0, end; first < n; first = end) {
        const srfGridMesh_t *g = (const srfGridMesh_t *)list[first]->data;
        for (end = first + 1; end < n; ++end) {
            const srfGridMesh_t *h = (const srfGridMesh_t *)list[end]->data;
            if (g->lodRadius != h->lodRadius || !VectorCompare(g->lodOrigin, h->lodOrigin)) break;
        }
        // A split can expose a new midpoint to the next grid. Dimensions
        // only grow and are capped at MAX_GRID_SIZE in both directions.
        if (end == first + 1) continue;
        int before;
        do {
            before = splits;
            for (int i = first; i < end; ++i) {
                while (StitchGrid(list + first, end - first, list[i])) ++splits;
            }
        } while (before != splits);
    }
    ri.Free(list);
    return splits;
}
