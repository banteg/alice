"""Restore renderer declarations and inlining in the private VC9 comparison copy."""

import re


class Source:
    """Keep replacements inside the intended function of the pinned revision."""

    def __init__(self, root, name):
        self.path = root / name
        self.text = self.path.read_text(encoding="latin1")

    def replace(self, old, new, count=1):
        if self.text.count(old) != count:
            raise ValueError(f"unexpected {old!r} count in {self.path}")
        self.text = self.text.replace(old, new)

    def sub(self, pattern, replacement, count=1):
        self.text, n = re.subn(pattern, replacement, self.text, flags=re.MULTILINE)
        if n != count:
            raise ValueError(f"unexpected {pattern!r} count in {self.path}")

    def function(self, start, edit):
        p = self.text.index(start)
        q = self.text.index("\n}", p) + 2
        self.replace(self.text[p:q], edit(self.text[p:q]))

    def rename(self, start, names):
        # Exclude structure members such as ent->e.origin.
        self.function(
            start,
            lambda body: re.sub(
                r"(?<![.>])\b(" + "|".join(names) + r")\b", lambda m: names[m[0]], body
            ),
        )

    def save(self):
        self.path.write_bytes(self.text.encode("latin1"))


def inlined_calls(root):
    # S_FRAMEPROC records which helpers were actually inlined. Three
    # GL_TexEnv calls also recover the lexical scope of GL_State's statics.
    s = Source(root, "tr_backend.c")
    s.sub(
        r"if \( glState\.texEnv\[glState\.currenttmu\] != (GL_\w+) \)\s*"
        r"\{\s*glState\.texEnv\[glState\.currenttmu\] = \1;\s*"
        r"qglTexEnvf\( GL_TEXTURE_ENV, GL_TEXTURE_ENV_MODE, \1 \);\s*\}",
        r"GL_TexEnv( \1 );",
        3,
    )
    s.save()

    s = Source(root, "tr_draw.c")
    s.replace("int fade, const byte *data)", "int a, const byte *data)")
    # The two loading-screen calls have one extra level of indentation.
    s.sub(
        r"^\t\tSet2DWindow\( 0, 0, glConfig\.vidWidth, glConfig\.vidHeight, .+ \);$",
        "\t\tSetFull2DWindow( qtrue );",
        2,
    )
    s.save()

    s = Source(root, "tr_font.cpp")
    s.replace(
        "R_GetFontHeight( font ) * scaley",
        "(font ? (float)(s_fontGeneralScale * s_fontHeightScale * font->height) : 0.f) * scaley",
    )
    s.save()

    s = Source(root, "tr_util.cpp")
    s.replace("float scale;\n\n\tscale = tr.identityLightByte;\n\n\t", "")
    s.replace("= scale * ", "= tr.identityLightByte * ", 3)
    s.function(
        "void RB_Vertex2f(",
        lambda t: t[: t.index("{")] + "{\n\tRB_Vertex3f( x, y, 0 );\n}",
    )
    s.replace(
        "RB_Color4f( col[0], col[1], col[2], 1.0 );",
        "RB_Color3f( col[0], col[1], col[2] );",
    )
    s.save()


def particles(root):
    s = Source(root, "tr_ghost.cpp")
    # The two callers store the randomized angle. The direction helper
    # consumes it without a named double at the trigonometric calls.
    s.replace(
        "double a;\n\n\ta = angle * ( M_PI / 180.0 );\n\treturn Vector( cos( a ), -sin( a ), 0 );",
        "return Vector( cos( angle * ( M_PI / 180.0 ) ), -sin( angle * ( M_PI / 180.0 ) ), 0 );",
    )
    for name, args in (
        ("velocity", "angle, anglevar"),
        ("acceleration", "accelangle, accelanglevar"),
    ):
        fields = "this->" + args if name == "velocity" else args
        s.replace(
            f"{name} = CalculateDirection( RandomizeAngle( {args} ) );",
            f"float angle = RandomizeAngle( {fields} );\n\t{name} = CalculateDirection( angle );",
        )
    # All 19 leading particle accessors and both GhostManager special
    # members carry the compiler's explicit inline flag.
    first, rest = s.text.split("\nfloat RandomizeRange(", 1)
    first, count = re.subn(
        r"^((?:Vector|float|int) Particle(?:Emitter)?::)",
        r"inline \1",
        first,
        flags=re.MULTILINE,
    )
    if count != 19:
        raise ValueError("unexpected particle accessor count")
    s.text = first + "\nfloat RandomizeRange(" + rest
    s.sub(r"^(GhostManager::~?GhostManager\()", r"inline \1", 2)
    s.save()


def shading(root):
    s = Source(root, "tr_shade_calc.c")
    for name, aliases in (
        ("B", {"out": "result", "points": "b"}),
        ("InterpolateTexcoord", {"out": "result", "in": "x"}),
        ("InterpolateNormal", {"out": "result", "in": "x"}),
    ):
        s.rename(f"static void {name}(", aliases)
        s.replace(f"static void {name}(", f"static __inline void {name}(")
    s.replace(
        "void LocalMatrixTransformVector(", "__inline void LocalMatrixTransformVector("
    )
    # Give the original interpolation helper its real call. VC9 scalarizes
    # the array, inlines this call and retains the same out-of-line copy.
    s.sub(r"^static void InterpolateNormal3\([^\n]*\n(?s:.*?)^}\n", "")
    s.sub(r"^\tif \( 0 \) \{\n\t\tInterpolateNormal\([^\n]*\n\t}\n", "")
    s.replace("vec3_t\tN1, N2, N3;", "vec3_t\tN1, N2, N3;\n\tvec3_t\tN[3];")
    s.replace(
        "VectorCopy( tess.normal[i3], N3 );",
        "VectorCopy( tess.normal[i3], N3 );"
        + "".join(f"\n\t\tVectorCopy( N{i + 1}, N[{i}] );" for i in range(3)),
    )
    s.replace(
        "InterpolateNormal3( tess.normal[ tess.numVertexes ], N1, N2, N3, uu, vv );",
        "InterpolateNormal( tess.normal[ tess.numVertexes ], N, uu, vv );",
    )

    def density(body):
        if body.count("vec3_t\tinside;") != 2:
            raise ValueError("unexpected fog temporaries")
        return (
            body.replace("\t\t\tvec3_t\tinside;\n", "")
            .replace("int\t\t\ti;", "int i;\n\tvec3_t inside;")
            .replace(
                "l = ( DotProduct( inside, inside ) );",
                "l = DotProduct( inside, inside );",
            )
        )

    s.function("void RB_CalcAlphaFogDensities(", density)
    s.save()

    s = Source(root, "tr_sphere_shade.cpp")
    s.rename(
        "bool R_Sphere_CalculateSphereOrigin(",
        {
            "center": "sphereOrigin",
            "origin": "worldSpaceOrigin",
            "lightOrigin": "origin",
        },
    )
    s.replace("float q_fabs(", "inline float q_fabs(")
    s.replace("\tfloat          value;\n", "")
    s.sub(
        r"value = tr\.identityLight \* 32\.0;\s*(?:light_offset\[\d\] = value;\s*){3}",
        "VectorSet( light_offset, "
        + ", ".join(["tr.identityLight * 32.0"] * 3)
        + " );\n\t\t",
    )
    s.save()


def shadows(root):
    s = Source(root, "tr_shadows.c")
    # The original has three separate counter locations and a single
    # distance temporary shared by the projections and the winding clip.
    s.replace("counts[3];", "partialFaces, clippedFaces, wholeFaces;")
    s.replace(
        "counts[0] = 0;\n\tcounts[1] = 0;\n\tcounts[2] = 0;",
        "clippedFaces = 0;\n\tpartialFaces = 0;\n\twholeFaces = 0;",
    )
    for i, name in enumerate(("partialFaces", "clippedFaces", "wholeFaces")):
        s.replace(f"counts[{i}]++;", f"{name}++;")
    s.sub(r"^\tfloat\s+proj;\n", "")
    s.sub(r"^\s*proj = -proj;\n", "", 6)
    s.replace("proj = DotProduct(", "dist = DotProduct(", 6)
    s.replace(", proj, ", ", -dist, ", 6)

    # The line table assigns one PC to each complete vector projection,
    # bounds guard and loop test. Preserve the original arithmetic order.
    for a, b in (
        ("xyz", "ground"),
        ("lightDir", "tess.normal[ tess.indexes[ i + 1 ] ]"),
    ):
        s.replace(
            f"DotProduct( {a}, {b} )",
            " + ".join(f"{a}[{i}] * {b}[{i}]" for i in range(3)),
        )
    projection = [
        f"shadowVerts[i].xyz[{i}] = tess.xyz[i][{i}] - light[{i}] * h" for i in range(3)
    ]
    s.replace(";\n\t\t".join(projection), ", ".join(projection))
    s.replace(
        "p2[2] = psPlanes[j].normal[2] * psPlanes[j].dist;",
        "VectorScale( psPlanes[j].normal, psPlanes[j].dist, p2 );",
    )
    s.sub(
        r"clippedFaces\+\+;\s*continue;\s*}\s*if \( shadowTris\[j\].numInside == 3 \)",
        "clippedFaces++;\n\t\t\t} else if ( shadowTris[j].numInside == 3 )",
    )
    s.sub(
        r"SHADER_MAX_VERTEXES - 3 \) \{\s*return;\s*}\s*if \( tess.numIndexes >= SHADER_MAX_INDEXES - 3",
        "SHADER_MAX_VERTEXES - 3 || tess.numIndexes >= SHADER_MAX_INDEXES - 3",
    )
    s.sub(
        r"k < psPlanes\[i\].numPoints; k\+\+ \) \{\s*if \( !w1 \) \{\s*break;\s*}",
        "k < psPlanes[i].numPoints && w1; k++ ) {",
    )
    s.save()


def restore(root):
    inlined_calls(root)
    particles(root)
    shading(root)
    shadows(root)
    s = Source(root, "tr_sky_portal.cpp")
    # Use the shared parser for both the out-of-line copy and its inline use.
    s.replace(
        'sscanf( s, "%f %f %f", &newParms.or.origin[0], &newParms.or.origin[1], &newParms.or.origin[2] ) != 3',
        "!VectorFromString( s, newParms.or.origin )",
    )
    # Preserve the x87 rounding point without introducing a named temporary.
    s.replace("\tfloat      v;\n", "")
    s.sub(
        r"v = \( (\S+) ([<>]) (\S+) \) \? \1 : \3;\n\t\t\1 = v;",
        lambda m: (
            f"{m[1]} = (float)( (double){'min' if m[2] == '<' else 'max'}( {m[1]}, {m[3]} ) );"
        ),
        6,
    )
    s.save()

    s = Source(root, "tr_sky.c")
    s.replace(
        "FillCloudBox( int stage )", "FillCloudBox( shader_t *shader, int stage )"
    )
    s.replace("FillCloudBox( i );", "FillCloudBox( shader, i );")
    s.save()

    s = Source(root, "tr_curve.c")
    s.replace("float subdivisions,", "float subdivide,")
    s.replace("maxLen <= subdivisions", "maxLen <= subdivide")
    s.save()

    s = Source(root, "tr_mesh.c")
    for name in ("QuatMult", "R_GetBone"):
        s.replace(f"void {name}(", f"__inline void {name}(")
    s.save()

    # Both have S_LPROC32, hence internal linkage.
    for filename, decl in (
        ("tr_sprite.c", "int CullSprite("),
        ("tr_shader.c", "void ComputeStageIteratorFunc("),
    ):
        s = Source(root, filename)
        s.replace(decl, "static " + decl)
        s.save()
