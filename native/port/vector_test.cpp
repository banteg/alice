#include <new>
#include "vector.h"

static bool check(const char *text, float x, float y, float z) {
    // Poison the storage so an unparsed component cannot pass by chance.
    Vector storage(17, 23, 41);
    Vector *v = new (&storage) Vector(text);
    if (v->x == x && v->y == y && v->z == z) return true;
    fprintf(stderr, "Vector(%s) = %g %g %g\n", text ? text : "null", v->x, v->y, v->z);
    return false;
}

int main() {
    return !(check(NULL, 0, 0, 0) && check("", 0, 0, 0) &&
             check(" ", 0, 0, 0) && check("bad", 0, 0, 0) &&
             check("-2", -2, 0, 0) && check("1 3.5", 1, 3.5, 0) &&
             check("1.25 -4 3)", 1.25f, -4, 3));
}
