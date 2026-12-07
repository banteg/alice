// Only compiled into the local automation module. Exercise the real prop
// list and tag transforms with two copies of the same camera animation.
#include "scene.h"

static void TestSceneCamera(Entity &player) {
    int tag = gi.Tag_NumForName(player.edict->s.modelindex, "origin");
    const int originalCount = player.numchildren;
    const Vector start = player.origin;
    Animate *attached = new Animate;
    attached->setModel("fx_bulletcam.tik");
    if (tag < 0 || !attached->attach(player.entnum, tag, qtrue, vec_zero))
        gi.Error(ERR_DROP, "Missing player tag or free camera slot");

    int count = 0;
    Entity *props[MAX_MODEL_CHILDREN];
    while (player.numchildren < MAX_MODEL_CHILDREN) {
        Entity *prop = new Entity;
        if (!prop->attach(player.entnum, tag, qtrue, vec_zero))
            gi.Error(ERR_DROP, "Could not fill prop slots");
        props[count++] = prop;
    }
    int slots[MAX_MODEL_CHILDREN];
    memcpy(slots, player.children, sizeof(slots));
    Animate *extra = new Animate;
    extra->setModel("fx_bulletcam.tik");
    if (extra->attach(player.entnum, tag, qtrue, vec_zero))
        gi.Error(ERR_DROP, "Attached camera beyond prop capacity");

    for (int step = 0; step < 3; ++step) {
        player.setOrigin(start + Vector(10, -3, 5) * step);
        Vector target, eye, fullTarget, fullEye;
        AliceCameraTags(player, *attached, target, eye);
        AliceCameraTags(player, *extra, fullTarget, fullEye);
        if (player.numchildren != MAX_MODEL_CHILDREN ||
            memcmp(slots, player.children, sizeof(slots)) ||
            !attached->GetTag("tag_camera", &eye) ||
            !attached->GetTag("tag_target", &target) ||
            (attached->origin - extra->origin).length() > 0.001f ||
            (eye - fullEye).length() > 0.001f || (target - fullTarget).length() > 0.001f)
            gi.Error(ERR_DROP, "Detached camera differs from attached camera");
        printf("PROBE camera step=%d slots=%d anchor=%.2f,%.2f,%.2f\n",
               step, player.numchildren, extra->origin.x, extra->origin.y, extra->origin.z);
    }
    player.setOrigin(start);
    delete extra;
    while (count) delete props[--count];
    delete attached;
    if (player.numchildren != originalCount)
        gi.Error(ERR_DROP, "Unexpected change to prop list");
}
