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
    // Only the private English stream uses Opus. Its packer checks the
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

// The two PC editions share this exact script. Change the selected copy
// before the game compiles it. Keep the same length and source line numbers.
static void repairKnight(char *text) {
    static const struct {
        int line;
        const char *from, *to;
    } edits[] = {
        {32, "knight_11_13_thread", "knight_11_10_thread"},
        // From 2, both buttons point at missing functions.
        {375, "knight_11_19_thread", "knight_11_10_thread"},
        {376, "knight_11_4_thread", "knight_11_5_thread"},
        // The second losing move already places the controls on 10 but
        // duplicates the east move to 12. Send the piece west as well.
        {771, "knight_11_13_thread", "knight_11_10_thread"},
        {779, "\"e\", 12", "\"w\", 10"},
        // From 16, show the same moves. South goes via 4 to exit 5.
        {1055, "$kntrig_w", "$kntrig_s"},
        {1056, "$kntrig_s.thread( \"knight_11_13", "$kntrig_w.thread( \"knight_11_10"},
        // No west arrow is shown on 20 after arriving from 24.
        {1366, "$kntrig_w.triggerable();", ""},
        {1482, "knight_26_22_thread", "knight_26_18_thread"},
    };
    char *sites[SDL_arraysize(edits)];
    int line = 1;
    for (size_t i = 0; i < SDL_arraysize(edits); ++i) {
        while (line < edits[i].line) {
            text = strchr(text, '\n');
            if (!text) return;
            ++text;
            ++line;
        }
        sites[i] = strstr(text, edits[i].from);
        if (!sites[i] || sites[i] >= text + strcspn(text, "\r\n") ||
            strlen(edits[i].to) > strlen(edits[i].from)) return;
    }
    for (size_t i = 0; i < SDL_arraysize(edits); ++i) {
        memset(sites[i], ' ', strlen(edits[i].from));
        memcpy(sites[i], edits[i].to, strlen(edits[i].to));
    }
}

int AliceReadGameFile(const char *path, void **buffer, qboolean quiet) {
    int size = FS_ReadFileEx(path, buffer, quiet);
    static const FileId knight = {40946, 0x01e99d3e};
    if (buffer && size == knight.size &&
        !Q_stricmp(path, "maps/cinematics/knight_puzzle.scr") &&
        !Cvar_VariableIntegerValue("com_retailData") && matches(*buffer, size, knight))
        repairKnight(*buffer);
    return size;
}
