// Use the engine's view of both module ABIs, including its shorter gentity_t.
#include "server.h"
#include "client.h"
#include <SDL3/SDL_loadso.h>
#include <SDL3/SDL_error.h>

typedef game_export_t *(*game_entry)(game_import_t *);
typedef clientGameExport_t *(*client_entry)(void);

#define CHECK(test) do { if (!(test)) { \
    fprintf(stderr, "%s failed. %s\n", #test, SDL_GetError()); return 1; \
} } while (0)

int main(int argc, char **argv) {
    CHECK(argc == 3);
    for (int pass = 0; pass < 2; ++pass) {
        SDL_SharedObject *game = SDL_LoadObject(argv[1]);
        CHECK(game);
        SDL_SharedObject *client = SDL_LoadObject(argv[2]);
        CHECK(client);
        game_entry load_game = (game_entry)SDL_LoadFunction(game, "GetGameAPI");
        client_entry load_client = (client_entry)SDL_LoadFunction(client, "GetCGameAPI");
        CHECK(load_game && load_client);
        game_import_t imports = {0};
        game_export_t *g = load_game(&imports);
        clientGameExport_t *c = load_client();
        CHECK(g && g->apiversion == GAME_API_VERSION && g->gentitySize >= sizeof(gentity_t));
        CHECK(g->Init && g->Shutdown && g->Cleanup && g->SpawnEntities && g->RunFrame);
        CHECK(g->ClientBegin && g->ClientThink && g->ClientConnect && g->ClientDisconnect);
        CHECK(g->ReadLevel && g->WriteLevel && g->LevelArchiveValid);
        CHECK(c && c->CG_Init && c->CG_Shutdown && c->CG_DrawActiveFrame && c->CG_Draw2D);
        CHECK(c->CG_GetRendererConfig && c->CG_ConsoleCommand && c->CG_GetInterpState);
        printf("pass %d: API %d, entity stride %d, shared prefix %zu\n",
               pass + 1, g->apiversion, g->gentitySize, sizeof(gentity_t));
        SDL_UnloadObject(client);
        SDL_UnloadObject(game);
    }
    return 0;
}
