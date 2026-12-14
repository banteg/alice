// Compiled into each side module. Emscripten keeps these modules resident and
// its dlclose does not run destructors. The native host gets a fresh image
// for every new level, including the C++ event and class registries.
#include <math.h>
#include <stdint.h>
#include <stdlib.h>

#ifdef GAME_DLL
#define MODULE_ID 0
// The native Mac atan2f stays inside [-pi, pi]. The nearest binary32
// approximation to pi lies outside that interval. Crossing this boundary
// changes the 16-bit AngleMod result used by actor steering.
extern float __real_atan2f(float y, float x);
float __wrap_atan2f(float y, float x) {
    const float limit = 0x1.921fb4p+1f;
    float angle = __real_atan2f(y, x);
    return fabsf(angle) > limit ? copysignf(limit, angle) : angle;
}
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
