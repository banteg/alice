// Identify a specific retail file by virtual path, uncompressed size and
// PK3 CRC. Work on temporary buffers only. Unknown versions keep their data.
#include "q_shared.h"
#include "qcommon.h"
#include "retail.h"
#include <SDL3/SDL_stdinc.h>
#ifdef __EMSCRIPTEN__
#include "stream.h"
#endif

typedef struct {
    int size;
    Uint32 crc;
} FileId;

static qboolean matches(const byte *data, int size, FileId id) {
    if (!id.size) return !data && size == -1;
    return data && size == id.size && SDL_crc32(0, data, size) == id.crc;
}

static qboolean selected(const char *path, FileId id) {
    void *data;
    int size = FS_ReadFileEx(path, &data, qtrue);
    qboolean ok = matches(data, size, id);
    if (data) FS_FreeFile(data);
    return ok;
}

#define CAT   "sound/character/cheshire_cat/vo/"
#define QUEEN "sound/character/queen/vo/"
#define CPL   "sound/character/caterpillar/vo/"
#define LAIR  "maps/qlair.scr"

static const FileId germanScript = {21265, 0xb1e563ab};

typedef struct {
    const char *path;
    FileId wave, lip;
    FileId original;  // Spanish recordings have a second, matching timing file.
} Voice;

static const Voice germanIntro = {QUEEN "qnr002.wav", {885504, 0xf2873124}, {1291, 0x743fa183}};

static const Voice voices[] = {
    // Missing English timings, in both editions.
    {CAT "catz218.wav", {229938, 0x647a8ebe}},
    {CAT "catz304.wav", {235760, 0xf25e5a64}},
    {CAT "catz305.wav", {298200, 0x45cdb4ca}},
    {CAT "catz306.wav", {240934, 0xf4d63c53}},
    {CAT "catz307.wav", {280954, 0xeede663d}},
    {CAT "catz312.wav", {220298, 0x63571e24}},
    {CAT "catz501.wav", {222778, 0x5b6bfb4c}},
    // German, French and Spanish dubs with timings for shorter takes.
    {QUEEN "qnr003.wav", {678268, 0x40443048}, {1091, 0xa0d19e4e}},
    {QUEEN "qnr004.wav", {658816, 0x3f4a8e2e}, {1071, 0xb4cd46fa}},
    {QUEEN "qnr002.wav", {1056812, 0x697905d5}, {1562, 0x87429b48}},
    {QUEEN "qnr003.wav", {686834, 0xb4a1235d}, {1153, 0xfc0ea753}},
    {QUEEN "qnr004.wav", {658842, 0x7dec0c8f}, {1085, 0xb084a333}},
    {QUEEN "qnr002.wav", {1025486, 0xaa662217}, {1604, 0x65817a80}},
    {QUEEN "qnr003.wav", {657870, 0x8399e46f}, {1138, 0xcc31a9c2}},
    {QUEEN "qnr004.wav", {644376, 0x0ae58254}, {1061, 0xd214c84f}},
    // Spanish pack. The active timing files here belong to English lines.
    {CPL "cpl007.wav", {281002, 0xd9ada5d9}, {626, 0xf6bd1909}, {537, 0xcf8516bb}},
    {CPL "cpl008.wav", {830274, 0x40f1d740}, {1648, 0x6aa9d20b}, {1535, 0x4419a3bb}},
    {CPL "cpl009.wav", {490314, 0x32fb7599}, {915, 0x8bb6152f}, {896, 0x29cf6e82}},
    {CPL "cpl010.wav", {509982, 0xa4043bef}, {1033, 0x21e85e95}, {935, 0x8d5ac704}},
};

qboolean AliceSkipScriptWait(const char *path, int line, float seconds) {
    // The German script adds three seconds after waitForDialog to compensate
    // for its short first lip. Saved games carry their own compiled script,
    // so check the wait when it runs, including after a load.
    if (line != 110 || seconds != 3.0f || Q_stricmp(path, LAIR) ||
        Cvar_VariableIntegerValue("com_retailData")) return qfalse;
    return selected(LAIR, germanScript) &&
           selected(germanIntro.path, germanIntro.wave) &&
           selected(QUEEN "qnr002.lip", germanIntro.lip);
}

static const Voice *findVoice(const char *name, const byte *text, int size) {
    if (!Q_stricmp(name, germanIntro.path) && matches(text, size, germanIntro.lip))
        return selected(LAIR, germanScript) ? &germanIntro : NULL;
    for (size_t i = 0; i < SDL_arraysize(voices); ++i) {
        const Voice *v = &voices[i];
        if (!Q_stricmp(name, v->path) && matches(text, size, v->lip)) return v;
    }
    return NULL;
}

static unsigned little16(const byte *p) {
    return p[0] | (p[1] << 8);
}

static Uint32 little32(const byte *p) {
    return little16(p) | (little16(p + 2) << 16);
}

// These particular WAVs are mono 16-bit PCM. Use the data chunk length,
// since one file also carries metadata after the samples.
static int envelope(const byte *data, int size, float *duration, byte *out, int capacity) {
    const int rate = 22050, hz = 20;
    if (size < 44 || memcmp(data, "RIFF", 4) || memcmp(data + 8, "WAVEfmt ", 8) ||
        memcmp(data + 36, "data", 4) || little16(data + 20) != 1 ||
        little16(data + 22) != 1 || little32(data + 24) != rate ||
        little16(data + 34) != 16) return 0;
    Uint32 bytes = little32(data + 40);
    if (!bytes || (bytes & 1) || bytes > (Uint32)(size - 44)) return 0;
    int samples = bytes / 2;
    int frames = (samples * hz + rate - 1) / rate;
    if (frames + 1 > capacity) return 0;

    // The actor samples one mouth angle every 50 ms. Normalize the mean
    // absolute amplitude per window and leave a final closed-mouth sample.
    int peak = 1;
    int mean[512];
    if (frames > (int)SDL_arraysize(mean)) return 0;
    for (int i = 0; i < frames; ++i) {
        int start = i * rate / hz;
        int end = SDL_min((i + 1) * rate / hz, samples);
        int sum = 0;
        for (int j = start; j < end; ++j)
            sum += abs((Sint16)little16(data + 44 + 2 * j));
        mean[i] = sum / (end - start);
        if (mean[i] > peak) peak = mean[i];
    }
    for (int i = 0; i < frames; ++i) out[i] = mean[i] * 255 / peak;
    out[frames] = 0;
    *duration = (float)samples / rate;
    return frames + 1;
}

static void restoreTiming(const Voice *v, byte *text) {
    char path[MAX_QPATH];
    Com_sprintf(path, sizeof(path), CPL "old/%.6s.lip", v->path + strlen(CPL));
    void *original;
    int size = FS_ReadFileEx(path, &original, qtrue);
    // All four matching files fit inside the active buffer, including the
    // terminator. Let the engine's ordinary lip parser consume the result.
    if (matches(original, size, v->original) && size <= v->lip.size)
        memcpy(text, original, size + 1);
    if (original) FS_FreeFile(original);
}

int AliceRepairLip(const char *name, byte *text, int size, float *duration,
                   byte *amplitudes, int capacity) {
    if (Cvar_VariableIntegerValue("com_retailData")) return 0;
    const Voice *v = findVoice(name, text, size);
    if (!v) return 0;

    void *wave;
    int length = FS_ReadFileEx(name, &wave, qtrue);
    if (!wave) return 0;
    int count = 0;
#ifdef __EMSCRIPTEN__
    // Both forms of the packed English release use Opus. Its packer checks the
    // retail PK3 hashes before encoding and preserves the exact sample count.
    if (StreamedMedia() && !v->lip.size) {
        void *decoded = StreamWave(wave, length, &length);
        if (decoded) {
            if (length == v->wave.size)
                count = envelope(decoded, length, duration, amplitudes, capacity);
            Z_Free(decoded);
        }
    } else
#endif
    if (matches(wave, length, v->wave)) {
        if (v->original.size) restoreTiming(v, text);
        else count = envelope(wave, length, duration, amplitudes, capacity);
    }
    FS_FreeFile(wave);
    return count;
}

// Apply edits to the selected script before compilation. Keep source line
// numbers stable for diagnostics and leave saved programs alone.
typedef struct {
    int line;
    const char *from, *to;
} ScriptEdit;

static const ScriptEdit knight[] = {
    {32, "knight_11_13_thread", "knight_11_10_thread"},
    // From 2, both buttons point at missing functions.
    {375, "knight_11_19_thread", "knight_11_10_thread"},
    {376, "knight_11_4_thread", "knight_11_5_thread"},
    // The second losing move already places the controls on 10 but
    // duplicates the east move to 12. Send the piece west as well.
    {771, "knight_11_13_thread", "knight_11_10_thread"},
    {779, "\"e\", 12", "\"w\", 10"},
    // From 16, show the same moves. South goes via 4 to exit 5.
    {1055, "knight_11_5_thread", "knight_11_10_thread"},
    {1056, "knight_11_13_thread", "knight_11_5_thread"},
    // No west arrow is shown on 20 after arriving from 24.
    {1366, "$kntrig_w.triggerable();", ""},
    {1482, "knight_26_22_thread", "knight_26_18_thread"},
};

#define BRIDGE_EXIT(line) {line, "releaseplayer();", \
    "releaseplayer(); $player.allow_cheshire(1); restoremusicvolume(2);"}
static const ScriptEdit garden2[] = {
    BRIDGE_EXIT(291), BRIDGE_EXIT(355), BRIDGE_EXIT(418),
};

static const ScriptEdit garden3[] = {
    {371, "trigger( \"$ice_quake1\" );", "$t71.open( $player ); trigger( \"$ice_quake1\" );"},
};

// The German recording has its own script with an extra line before the skip.
#define FORTRESS_EXIT(line) \
    {273, "trigger( \"$end_spawn1\" );", "skipthread(\"Null\"); trigger( \"$end_spawn1\" );"}, \
    {line, "Fortress1_End2();", "$drawbridge.stoploopsound(); Fortress1_End2();"}
static const ScriptEdit fortress[] = {FORTRESS_EXIT(534)};
static const ScriptEdit fortressDE[] = {FORTRESS_EXIT(535)};

static const ScriptEdit funhouse[] = {
    // An early skip can run before the actors move into place.
    {240, "level_ai( 0 );",
          "$dee_actor1_spawned.remove(); $dum_actor1_spawned.remove(); "
          "$fakeplayer.warpto( \"$alice_pos2\" ); $hatter_actor1.show(); level_ai( 0 );"},
    {286, "$dee_spawned", "$dee_actor1_spawned"},
    {287, "$dum_spawned", "$dum_actor1_spawned"},
    {345, "$alice_watch1.follow", "skipthread(\"Null\"); $alice_watch1.follow"},
};

// The script declares a spare completion flag for each suit. Reset the flag
// when the room arms and accept only the first answer, even if two callbacks
// were already queued on the same tick.
#define KEEP_ARM(line, suit) {line, "$hatter_" suit "_hurt.triggerable();", \
    suit "_complete = 0; $hatter_" suit "_hurt.triggerable();"}
#define KEEP_ANSWER(suit) "if (" suit "_complete) { return; } " suit "_complete = 1; "
// All six losses originally disabled Diamond after the half-second fade.
#define KEEP_LOSS(line, late, suit) \
    {line, "$spade_guards.remove();", KEEP_ANSWER(suit) \
        "$hatter_" suit "_hurt.nottriggerable(); $jabber_" suit "_hurt.nottriggerable(); " \
        "$tweedle_" suit "_hurt.nottriggerable(); $spade_guards.remove();"}, \
    {late,   "$hatter_diamond_hurt.nottriggerable();", ""}, \
    {late + 1, "$jabber_diamond_hurt.nottriggerable();", ""}, \
    {late + 2, "$tweedle_diamond_hurt.nottriggerable();", ""}
#define KEEP_WIN(line, suit, bust) \
    {line, "$spade_guards.remove();", KEEP_ANSWER(suit) "$spade_guards.remove();"}, \
    {line + 13, "trigger( \"$" bust "\" );", "$" bust ".smash( -1, 1 );"}
static const ScriptEdit keep[] = {
    KEEP_ARM(60, "diamond"), KEEP_ARM(81, "spade"), KEEP_ARM(102, "club"),
    KEEP_LOSS(189, 197, "diamond"),
    KEEP_LOSS(220, 227, "club"),
    KEEP_LOSS(250, 257, "diamond"),
    KEEP_LOSS(280, 287, "spade"),
    KEEP_LOSS(310, 317, "club"),
    KEEP_LOSS(340, 347, "spade"),
    KEEP_WIN(370, "club", "tweedle_club"),
    KEEP_WIN(396, "spade", "hatter_spade"),
    KEEP_WIN(422, "diamond", "jabber_diamond"),
};

typedef struct {
    const char *path;
    FileId file;
    const ScriptEdit *edits;
    size_t count;
} Script;

#define SCRIPT(name, size, crc, edits) \
    {"maps/cinematics/" name ".scr", {size, crc}, edits, SDL_arraysize(edits)}
static const Script scripts[] = {
    SCRIPT("knight_puzzle", 40946, 0x01e99d3e, knight),
    SCRIPT("garden2_cinematics", 20148, 0xe720d976, garden2),
    SCRIPT("garden3_cinematics", 10847, 0x3becfa5c, garden3),
    SCRIPT("fortress1_cinematics", 14697, 0x3817af27, fortress),
    SCRIPT("fortress1_cinematics", 14767, 0xcb0284da, fortressDE),
    SCRIPT("funhouse_cinematics", 21347, 0x19f3f661, funhouse),
    SCRIPT("keep_cinematics", 23730, 0x071570df, keep),
};

static int repairScript(const Script *script, void **buffer) {
    int size = script->file.size;
    for (size_t i = 0; i < script->count; ++i) {
        const ScriptEdit *edit = &script->edits[i];
        size += (int)strlen(edit->to) - (int)strlen(edit->from);
    }

    const char *src = *buffer, *line = src;
    char *copy = Hunk_AllocateTempMemory(size + 1), *out = copy;
    int number = 1;
    for (size_t i = 0; i < script->count; ++i) {
        const ScriptEdit *edit = &script->edits[i];
        while (number < edit->line) {
            line = strchr(line, '\n');
            if (!line) goto unchanged;
            ++line;
            ++number;
        }
        const char *at = strstr(line, edit->from);
        if (!at || at < src || at + strlen(edit->from) > line + strcspn(line, "\r\n"))
            goto unchanged;
        memcpy(out, src, at - src);
        out += at - src;
        memcpy(out, edit->to, strlen(edit->to));
        out += strlen(edit->to);
        src = at + strlen(edit->from);
    }
    memcpy(out, src, size + 1 - (out - copy));
    // Replace the allocation, preserving the one outstanding FS_FreeFile.
    Hunk_FreeTempMemory(*buffer);
    *buffer = copy;
    return size;

unchanged:
    Hunk_FreeTempMemory(copy);
    return script->file.size;
}

int AliceReadGameFile(const char *path, void **buffer, qboolean quiet) {
    int size = FS_ReadFileEx(path, buffer, quiet);
    if (!buffer || size < 0 || Cvar_VariableIntegerValue("com_retailData")) return size;
    for (size_t i = 0; i < SDL_arraysize(scripts); ++i) {
        const Script *script = &scripts[i];
        if (size == script->file.size && !Q_stricmp(path, script->path) &&
            matches(*buffer, size, script->file))
            return repairScript(script, buffer);
    }
    return size;
}
