#ifndef ALICE_SCENE_H
#define ALICE_SCENE_H

#include "specialfx.h"

static inline Vector AlicePusherStep(Entity &part, float seconds) {
    Vector move = part.velocity * seconds;
    // The three flusher platforms in tower2 gain speed while occupied.
    // Limit each translation without changing the spring's stored velocity.
    if (!strncmp(part.TargetName(), "flusher", 7)) {
        if (move.z > 4) move.z = 4;
        if (move.z < -4) move.z = -4;
        // The last step can be shorter than four. Correcting it later in
        // Touched would leave Alice below the stopped platform for a tick.
        if (move.z < 0 && part.isSubclassOf(SinkObject)) {
            float remaining = static_cast<SinkObject &>(part).RemainingTravel();
            if (remaining < -move.z) move.z = remaining > 0 ? -remaining : 0;
        }
    }
    return move;
}

static inline void AliceCameraTags(Entity &player, Entity &camera, Vector &target, Vector &eye) {
    // A full prop list can prevent the animated camera from attaching.
    // Follow the same tag as Entity::setOrigin without taking a child slot.
    if (camera.edict->s.parent == ENTITYNUM_NONE) {
        Vector anchor;
        if (!player.GetTag("origin", &anchor)) anchor = player.origin;
        camera.setOrigin(anchor);
    }
    camera.GetTag("tag_target", &target);
    camera.GetTag("tag_camera", &eye);
}

#endif
