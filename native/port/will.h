#ifndef ALICE_WILL_H
#define ALICE_WILL_H

// Retail granted 0.3 (Easy) or 0.1 (Medium) for each input command in
// one 50 ms server frame per second. At 85 fps that averages 4.25 commands.
// The original 20 fps input journal had exactly one command in that window.
static inline float AliceRefillWill(float will, float maximum, int skill,
                                    int now, int elapsed, int legacy20) {
    if (skill != 0 && skill != 1) return will;
    if (elapsed <= 0 || now < 1000 || now / 1000 == (now - elapsed) / 1000) return will;

    float limit = skill == 1 && maximum > 10 ? 10 : maximum;
    if (will >= limit) return will;
    float commands = legacy20 ? 1.0f : 85.0f / 20.0f;
    float next = will + (skill == 0 ? 0.3f : 0.1f) * commands;
    return next < limit ? next : limit;
}

#endif
