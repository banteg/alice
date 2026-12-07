// ALICE_AUTOMATION only. A second FILE receives exactly the same input
// stream. Separate launches can serialize different unused legacy fields.
static void CheckArchiveBytes(fileHandleData_t *fh) {
    unsigned char block[8192];
    FILE *direct = fh->reference;
    if (!direct) return;
    if (ftell(direct) != fh->memoryPos || fseek(direct, 0, SEEK_END) ||
        ftell(direct) != fh->memoryLength || fseek(direct, 0, SEEK_SET))
        Com_Error(ERR_FATAL, "Mismatched save cursor or length");
    int pos = 0;
    while (pos < fh->memoryLength) {
        size_t n = fh->memoryLength - pos;
        if (n > sizeof(block)) n = sizeof(block);
        if (fread(block, 1, n, direct) != n || memcmp(block, fh->memoryBuffer + pos, n))
            Com_Error(ERR_FATAL, "Buffered save differs from direct writes at block %d", pos);
        pos += (int)n;
    }
    fclose(direct);
    fh->reference = NULL;
    printf("SAVE_COMPARE size=%d crc=%08x\n", pos, SDL_crc32(0, fh->memoryBuffer, pos));
}
