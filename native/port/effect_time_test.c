#include "effect_time.h"
#include <stdio.h>

#define CHECK(expr) do { if (!(expr)) { fprintf(stderr, "%s failed\n", #expr); return 1; } } while (0)

int main(void) {
    const int rates[] = {20, 30, 60, 85, 120, 144, 240};
    for (unsigned i = 0; i < sizeof(rates) / sizeof(*rates); ++i) {
        int previous = 0;
        float growing = 1, shrinking = 1;
        for (int frame = 1; frame <= rates[i]; ++frame) {
            int now = frame * 1000 / rates[i];
            float dt = (now - previous) * 0.001f;
            growing = AliceEffectScale(growing, 0.75f, dt);
            shrinking = AliceEffectScale(shrinking, -0.75f, dt);
            previous = now;
        }
        CHECK(fabs(growing - exp(0.75)) < 0.00001);
        CHECK(fabs(shrinking - exp(-0.75)) < 0.00001);
        CHECK(AliceEffectScale(growing, 1, 0) == growing);
    }
    return 0;
}
