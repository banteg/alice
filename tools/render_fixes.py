"""Checked gameplay renderer changes, independent of the matching builds."""


def renderer(path, s, replace, region):
    def patch(old, new, count=1):
        nonlocal s
        s = replace(s, old, new, count)

    if path in ("qcommon/common.c", "cgame/cg_main.c"):
        patch('"cg_particledistanceratio", "150"', '"cg_particledistanceratio", "0"')
    if path == "qcommon/common.c":
        # The disc's default.cfg selects Win32 mode 3 (640x480). The SDL
        # requested size lives at mode 0. Keep saved settings and +set last.
        menu = r'Cbuf_AddText ("exec menu.cfg\n");'
        patch(
            menu,
            r'Cbuf_AddText ("seta r_mode 0\nseta r_subdivisions 1\n");' + "\n\t" + menu,
        )
    if path == "renderer/tr_init.c":
        patch("GAMMA: hardware w/", "GAMMA: window w/")
        # Targets_ReadPixels handles RGB grabs both before and after the
        # window-local presentation pass, including overbright compensation.
        for size in (
            "glConfig.vidWidth * glConfig.vidHeight",
            "destwidth * destheight",
        ):
            patch(
                "// gamma correct\n\tif ( ( tr.overbrightBits > 0 ) && glConfig.deviceSupportsGamma ) {\n"
                f"\t\tR_GammaCorrect( buffer + 18, {size} * 3 );\n\t}}",
                "",
            )
        patch('"r_roundImagesDown", "1"', '"r_roundImagesDown", "0"')
        patch('"GL_LINEAR_MIPMAP_NEAREST"', '"GL_LINEAR_MIPMAP_LINEAR"', 3)
        patch('"r_primitives", "0"', '"r_primitives", "2"')
        patch('"r_swapInterval", "0"', '"r_swapInterval", "1"')
        patch('"r_lodCurveError", "250"', '"r_lodCurveError", "4096"')
        patch('"r_lodbias", "0"', '"r_lodbias", "-2"')
        patch('"r_subdivisions", va( "%d", 4 )', '"r_subdivisions", "1"')
    if path == "renderer/tr_local.h":
        patch(
            "void GLimp_SetGamma(",
            "void GLimp_SetAnisotropy( int filter );\nvoid GLimp_SetGamma(",
        )
    # Avoid filtering across the border of the fog ramp, cinematics,
    # light projection, both sky layers and lightmaps.
    clamps = {
        "renderer/tr_image.c": 3,
        "renderer/tr_shader.c": 2,
        "renderer/tr_bsp.c": 1,
    }
    if path in clamps:
        patch("GL_CLAMP );", "GL_CLAMP_TO_EDGE );", clamps[path])
    if path == "renderer/tr_image.c":
        # Mipmapped uploads and live texture-mode changes bind the target
        # before setting its minification filter.
        mode = "qglTexParameterf(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, gl_filter_min);"
        for depth in (3, 2):
            line = "\n" + "\t" * depth + mode
            patch(
                line, line + "\n" + "\t" * depth + "GLimp_SetAnisotropy(gl_filter_min);"
            )
        patch("case GL_CLAMP:", "case GL_CLAMP_TO_EDGE:")
        # Rounding up can exceed the old 1024-column limit. Keep the
        # original four-tap filter and free scratch in reverse hunk order.
        patch(
            "p1[1024], p2[1024];",
            "*p1 = ri.Hunk_AllocateTempMemory(2 * sizeof(*p1) * outwidth), *p2 = p1 + outwidth;",
        )
        patch(
            "fracstep = inwidth*0x10000/outwidth;",
            "fracstep = (unsigned)inwidth*0x10000u/outwidth;",
        )
        patch(
            "pix4[3])>>2;\n\t\t}\n\t}",
            "pix4[3])>>2;\n\t\t}\n\t}\n\tri.Hunk_FreeTempMemory(p1);",
        )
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
