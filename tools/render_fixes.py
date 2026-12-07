"""Checked gameplay renderer changes, independent of the matching builds."""


def renderer(path, s, replace, region):
    def patch(old, new, count=1):
        nonlocal s
        s = replace(s, old, new, count)

    if path in ("renderer/tr_light.c", "renderer/tr_sphere_shade.cpp"):
        patch('#include "tr_local.h"', '#include "tr_local.h"\n#include "lighting.h"')
    if path == "renderer/tr_light.c":
        # Keep the original spherical direction decoding, accumulation and
        # final normalization. Only the selection of grid points changes.
        s = region(
            s,
            "int\t\tpos[3];",
            "totalFactor += factor;",
            """vec3_t direction;
    float totalFactor = 0;
    VectorClear(ent->ambientLight);
    VectorClear(ent->directedLight);
    VectorClear(direction);
    AliceLightCell cell = AliceSampleGrid(tr.world->lightGridData,
        tr.world->lightGridBounds, tr.world->lightGridOrigin, tr.world->lightGridSize,
        tr.world->lightGridInverseSize, lightOrigin);
    for (int i = 0; i < cell.count; ++i) {
        const byte *data = cell.samples[i].data;
        float factor = cell.samples[i].weight;
        int lat, lng;
        vec3_t normal;
        """,
        )
        patch(
            "&& tr.world->lightGridData &&", "&& tr.world && tr.world->lightGridData &&"
        )
        # Preserve the model origin when testing the radius of each dynamic
        # light. Bound the attenuation denominator for coincident origins.
        patch(
            "power = dl->radius * 30000.0 / ( d * d );",
            "power = dl->radius * 30000.0 / fmaxf(1.0f, d * d);",
        )
        for field in ("lightDirs", "lightColors"):
            patch(f"ent->{field}[ i ]", f"ent->{field}[ent->numLights]")
        patch("if ( !i ) {", "if ( !ent->numLights ) {")
    if path == "renderer/tr_sphere_shade.cpp":
        patch(
            "R_Sphere_BuildDLights( lights );",
            """R_Sphere_BuildDLights( lights );
    if (!backEnd.numSphereDlights) {
        backEnd.sphereExactDlights = qfalse;
        backEnd.sphereLightFunc = RB_Light_Sphere;
    }""",
        )
        s = region(
            s,
            "void R_Sphere_NormalizeColors( void ) {",
            "static void EmphasizeSphereColors(",
            """void R_Sphere_NormalizeColors( void ) {
    for (int i = 0; i < 6; ++i)
        AliceSphereColor(backEnd.sphereAmbient[i], tr.overbrightBits, backEnd.sphereExactDlights);
}
""",
        )
    return s
