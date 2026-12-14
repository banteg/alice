// Retain a single copy of each relocated data and BSS image. Reloading a
// level reuses its memory and function table slots, just as in the loader.
#include "q_shared.h"
#include "qcommon.h"
#include "image_sizes.h"
#include <stdbool.h>

typedef struct {
    size_t size;
    void *base, *initial;
    void (*init)(void), (*fini)(void);
    bool loaded;
} Image;

static Image images[] = {{GAME_IMAGE_SIZE}, {CLIENT_IMAGE_SIZE}};

ALICE_EXPORT void WebRegisterImage(int id, void *base, void (*init)(void), void (*fini)(void)) {
    Image *image = &images[id];
    if (image->initial) return;
    image->base = base;
    image->init = init;
    image->fini = fini;
    image->initial = malloc(image->size);
    if (!image->initial) abort();
    memcpy(image->initial, base, image->size);
    image->loaded = true;
}

static void load(Image *image) {
    if (!image->initial) Sys_Error("Missing Wasm module image");
    if (!image->loaded) {
        memcpy(image->base, image->initial, image->size);
        image->init();
        image->loaded = true;
    }
}

static void unload(Image *image) {
    if (!image->loaded) return;
    image->fini();
    image->loaded = false;
}

extern void *GetGameAPI(void *parms);
extern void *GetCGameAPI(void);
void *Sys_GetGameAPI(void *parms) { load(&images[0]); return GetGameAPI(parms); }
void *Sys_GetCGameAPI(void) { load(&images[1]); return GetCGameAPI(); }
void Sys_UnloadGame(void) { unload(&images[0]); }
void Sys_UnloadCGame(void) { unload(&images[1]); }
