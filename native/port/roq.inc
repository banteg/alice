// The current chunk's header is already in memory. Preload its payload
// and, when present, the following header. RoQPlayed counts bytes consumed
// by the decoder, so the buffered final frame still gets its turn.
static qboolean ReadRoQChunk(void) {
    long available = cin->ROQSize - cin->RoQPlayed - 8;
    long size = cin->RoQFrameSize;
    if (size > 65536 || size > available) return qfalse;
    if (size < available) {
        if (available - size < 8) return qfalse;
        size += 8;
    }
    return !size || Sys_StreamedRead(cin->file, (int)size, 1, cin->iFile) == size;
}
