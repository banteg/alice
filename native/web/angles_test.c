#include "angles.h"
#include <stdio.h>

int main(void) {
    // Native results at steering boundaries in Pool of Tears, Centipede
    // and Funhouse, plus the axes and diagonals used in range reduction.
    static const struct { float y, x, expected; } cases[] = {
        {0, -1, 0x1.921fb4p+1f},
        {-0.8955826163f, -0.4448951781f, -0x1.0413c8p+1f},
        {0.8955826759f, 0.4448951185f, 0x1.1c17dep+0f},
        {-0.6903845072f, 0.6903840899f, -0x1.921fbep-1f},
        {-0.6946613193f, 0.7193369865f, -0x1.89309ap-1f},
        {1, 0, 0x1.921fb6p+0f},
        {1, 1, 0x1.921fb6p-1f},
        {1, -1, 0x1.2d97c8p+1f},
    };
    for (unsigned i = 0; i < sizeof(cases) / sizeof(*cases); ++i) {
        float y = cases[i].y, x = cases[i].x;
        if (WebAtan2f(y, x) != cases[i].expected || WebAtan2f(-y, x) != -cases[i].expected) {
            fprintf(stderr, "Unexpected actor heading at %g, %g\n", y, x);
            return 1;
        }
    }
    return !signbit(WebAtan2f(-0.0f, 1)) || !isnan(WebAtan2f(NAN, 0));
}
