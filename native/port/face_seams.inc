// BSP faces have separate material samples even where positions coincide.
// Group exact copies so a repair never pulls an existing join apart.
typedef struct {
    srfSurfaceFace_t *face;
    int index, end, joined;
} faceCorner_t;

static float *CornerPosition(const faceCorner_t *c) {
    return c->face->points[c->index];
}

static int CompareCorners(const void *left, const void *right) {
    const float *a = CornerPosition(left), *b = CornerPosition(right);
    for (int i = 0; i < 3; ++i) {
        if (a[i] < b[i]) return -1;
        if (a[i] > b[i]) return 1;
    }
    return 0;
}

static int NearbyCorners(const float *a, const float *b) {
    return fabs(a[0] - b[0]) < .2 && fabs(a[1] - b[1]) < .2 && fabs(a[2] - b[2]) < .2;
}

static const float *AdjacentCorner(const faceCorner_t *c, int step) {
    int n = c->face->numPoints;
    return c->face->points[(c->index + n + step) % n];
}

// Require a whole shared edge, wound in opposite directions. A single
// nearby corner, a crease folded back on itself or a thin wall is ambiguous.
static int ShareEdge(const faceCorner_t *corners, int a, int b) {
    for (int i = a; i < corners[a].end; ++i) {
        for (int j = b; j < corners[b].end; ++j) {
            const faceCorner_t *p = &corners[i], *q = &corners[j];
            if (p->face == q->face) continue;
            if (DotProduct(p->face->plane.normal, q->face->plane.normal) <= 0) continue;
            if (NearbyCorners(AdjacentCorner(p, 1), AdjacentCorner(q, -1)) ||
                NearbyCorners(AdjacentCorner(p, -1), AdjacentCorner(q, 1))) return 1;
        }
    }
    return 0;
}

static void FaceNormal(const float *a, const float *b, const float *c, vec3_t result) {
    vec3_t u, v;
    VectorSubtract(b, a, u);
    VectorSubtract(c, a, v);
    CrossProduct(u, v, result);
}

// A third face can contain both positions as the ends of a tiny connector.
// Allow that edge to close only if the face still has area. Reject folds
// and never create a triangle out of a previously flat line.
static int CanJoin(const faceCorner_t *corners, int start, const float *to) {
    for (int i = start; i < corners[start].end; ++i) {
        srfSurfaceFace_t *face = corners[i].face;
        const float *from = CornerPosition(&corners[i]);
        const int *indices = (const int *)((byte *)face + face->ofsIndices);
        int kept = 0;
        for (int j = 0; j < face->numIndices; j += 3) {
            const float *p[3], *q[3];
            for (int k = 0; k < 3; ++k) {
                p[k] = face->points[indices[j + k]];
                q[k] = VectorCompare(p[k], from) ? to : p[k];
            }
            if (VectorCompare(q[0], q[1]) || VectorCompare(q[0], q[2]) ||
                VectorCompare(q[1], q[2])) continue;
            vec3_t before, after;
            FaceNormal(p[0], p[1], p[2], before);
            FaceNormal(q[0], q[1], q[2], after);
            if (DotProduct(before, after) <= 0) return 0;
            ++kept;
        }
        if (!kept) return 0;
    }
    return 1;
}

static void RemoveClosedTriangles(srfSurfaceFace_t *face) {
    int *indices = (int *)((byte *)face + face->ofsIndices);
    int kept = 0;
    for (int j = 0; j < face->numIndices; j += 3) {
        const float *a = face->points[indices[j]];
        const float *b = face->points[indices[j + 1]];
        const float *c = face->points[indices[j + 2]];
        if (VectorCompare(a, b) || VectorCompare(a, c) || VectorCompare(b, c)) continue;
        for (int k = 0; k < 3; ++k) indices[kept++] = indices[j + k];
    }
    face->numIndices = kept;
}

static int JoinFaceEdges(msurface_t *surfaces, int count) {
    int n = 0;
    for (int i = 0; i < count; ++i) {
        srfSurfaceFace_t *face = (srfSurfaceFace_t *)surfaces[i].data;
        if (face->surfaceType == SF_FACE) n += face->numPoints;
    }
    if (!n) return 0;
    faceCorner_t *corners = ri.Malloc(n * sizeof(*corners));
    n = 0;
    for (int i = 0; i < count; ++i) {
        srfSurfaceFace_t *face = (srfSurfaceFace_t *)surfaces[i].data;
        if (face->surfaceType != SF_FACE) continue;
        for (int j = 0; j < face->numPoints; ++j)
            corners[n++] = (faceCorner_t){face, j, 0, 0};
    }
    qsort(corners, n, sizeof(*corners), CompareCorners);
    for (int i = 0, end; i < n; i = end) {
        end = i + 1;
        while (end < n && !CompareCorners(&corners[i], &corners[end])) ++end;
        corners[i].end = end;
    }
    // The first unmodified position in coordinate order wins. Skip points
    // already moved so a sequence of small corrections cannot drag a seam.
    int moved = 0;
    for (int i = 0; i < n; i = corners[i].end) {
        if (corners[i].joined) continue;
        const float *a = CornerPosition(&corners[i]);
        for (int j = corners[i].end; j < n; j = corners[j].end) {
            if (corners[j].joined) continue;
            const float *b = CornerPosition(&corners[j]);
            if (b[0] - a[0] >= .2) break;
            if (!NearbyCorners(a, b) || !ShareEdge(corners, i, j) || !CanJoin(corners, j, a)) continue;
            corners[j].joined = 1;
            for (int k = j; k < corners[j].end; ++k) {
                VectorCopy(a, CornerPosition(&corners[k]));
                RemoveClosedTriangles(corners[k].face);
                ++moved;
            }
        }
    }
    ri.Free(corners);
    return moved;
}
