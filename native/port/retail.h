#ifndef ALICE_RETAIL_H
#define ALICE_RETAIL_H

// Called after the game filesystem has selected the active locale and mods.
int AliceReadGameFile(const char *path, void **buffer, qboolean quiet);
qboolean AliceSkipScriptWait(const char *path, int line, float seconds);
int AliceRepairLip(const char *name, byte *text, int size, float *duration,
                   byte *amplitudes, int capacity);

#endif
