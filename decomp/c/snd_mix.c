// The caller supplies a positive, even number of interleaved samples.
extern int *snd_p;
extern int snd_linear_count;
extern short *snd_out;

void S_WriteLinearBlastStereo16(void) {
    int n = snd_linear_count;
    int *src = snd_p;
    short *dest = snd_out;

    do {
        int left, right;
        n -= 2;
        left = src[n] >> 8;
        right = src[n + 1] >> 8;
        if (left > 32767) left = 32767;
        else if (left < -32768) left = -32768;
        if (right > 32767) right = 32767;
        else if (right < -32768) right = -32768;
        dest[n] = (short)left;
        dest[n + 1] = (short)right;
    } while (n);
}
