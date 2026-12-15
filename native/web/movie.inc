// The worker reads IVF packets in order and returns one RGBA frame at a
// time. The engine still owns the movie clock, soundtrack, skip and exit.
#include <emscripten.h>

EM_JS(void, StartMovie, (const byte *data, int size), {
    Module.movie = Module.openMovie(HEAPU8.slice(data, data + size));
});

EM_JS(int, NextMovieFrame, (byte *out), {
    const movie = Module.movie;
    const frame = movie.next();
    if (frame === null) return 0; // Decoder is still working.
    if (!frame) return -1;
    HEAPU8.set(frame, out);
    return 1;
});

EM_JS(void, EndMovie, (void), {
    if (Module.movie) Module.movie.close();
    Module.movie = null;
});

static void BeginIVF(void) {
    int size = cin->ROQSize;
    if (size < 32 || size > 32 * 1024 * 1024) Com_Error(ERR_DROP, "Invalid movie size");
    byte *data = malloc(size);
    if (!data) Com_Error(ERR_DROP, "No memory for movie");
    memcpy(data, cin->file, 16);
    if (FS_Read(data + 16, size - 16, cin->iFile) != size - 16) {
        free(data);
        Com_Error(ERR_DROP, "Truncated movie");
    }
    StartMovie(data, size);
    free(data);
    cin->roqFPS = 30;
    cin->startTime = Com_Milliseconds();
}

static void RunIVF(void) {
    while (cin->tfps > cin->numQuads) {
        int next = NextMovieFrame(cin->linbuf);
        if (!next) return;
        if (next < 0) {
            cin->status = cin->holdAtEnd ? FMV_IDLE : FMV_EOF;
            break;
        }
        cin->buf = cin->interlaced ? RoQFetchInterlaced((uint32_t *)cin->linbuf) : cin->linbuf;
        cin->numQuads++;
    }
}
