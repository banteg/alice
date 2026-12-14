// Compiled into each side module. Emscripten keeps these modules resident and
// its dlclose does not run destructors. The native host gets a fresh image
// for every new level, including the C++ event and class registries.
#include <stdint.h>
#include <stdlib.h>

#ifdef GAME_DLL
#include "angles.h"
#define MODULE_ID 0
float __wrap_atan2f(float y, float x) { return WebAtan2f(y, x); }
#else
#define MODULE_ID 1
#endif

extern void WebRegisterImage(int id, void *base, void (*init)(void), void (*fini)(void));
extern void __wasm_call_ctors(void);
// Imported immutable WebAssembly global from the dynamic linking ABI.
extern const uintptr_t __attribute__((address_space(1))) __memory_base;

typedef struct Destructor {
    void (*call)(void *);
    void *arg;
    struct Destructor *next;
} Destructor;
static Destructor *last;

int __wrap___cxa_atexit(void (*fn)(void *), void *arg, void *dso) {
    Destructor *entry = malloc(sizeof(*entry));
    if (!entry) abort();
    *entry = (Destructor){fn, arg, last};
    last = entry;
    return 0;
}

static void shutdown(void) {
    while (last) {
        Destructor *entry = last;
        last = entry->next;
        entry->call(entry->arg);
        free(entry);
    }
}

static void restart(void) { __wasm_call_ctors(); }

// Run after relocation and before any C++ global constructors.
__attribute__((constructor(101))) static void register_image(void) {
    WebRegisterImage(MODULE_ID, (void *)__memory_base, restart, shutdown);
}
