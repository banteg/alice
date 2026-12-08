// The 2011 layout uses unnamed labels around the controls_pc illustration.
// Keep the original localized captions, but follow the actual JOY bindings.
#include "keycodes.h"
#include "uibindbutton.h"
#include "uiwindowmanager.h"

extern "C" const char *PadDiagramCommand(int key);
extern "C" const char *PadDiagramGlyph(int key);

namespace {
void DiagramGlyphs(UIWidget *art, float alpha) {
    if (!PadDiagramGlyph(K_JOY15)) return;
    // The letters are part of the original 640 x 480 texture. Draw in the
    // same coordinate system, through the widget's scaling and clipping.
    static const struct { int key, x, y, width; } marks[] = {
        {K_JOY9, 225, 141, 18}, {K_JOY10, 414, 141, 18},
        {K_JOY11, 242, 170, 23}, {K_JOY12, 398, 170, 23},
        {K_JOY13, 397, 212, 18}, {K_JOY14, 417, 233, 18},
        {K_JOY15, 397, 254, 18}, {K_JOY16, 376, 233, 18},
    };
    UIFont font("verdana-12");
    font.setNonScaled(false);
    if (font.getHeight() <= 0) return;
    font.setColor(UColor(1.0f, 0.91f, 0.66f, alpha));
    const UColor ink(0.15f, 0.10f, 0.05f, 1.0f);
    for (unsigned i = 0; i < sizeof(marks) / sizeof(marks[0]); ++i) {
        const char *name = PadDiagramGlyph(marks[i].key);
        if (!name) continue;
        float x = marks[i].x, y = marks[i].y, w = marks[i].width;
        float sy = 13.0f / font.getHeight();
        float sx = sy;
        int width = font.getWidth(name, -1);
        if (width * sx > w - 2) sx = (w - 2) / width;
        // Disjoint strips avoid double darkening during a menu fade.
        art->DrawBox(x - w/2 + 3, y - 8, w - 6, 16, ink, alpha);
        for (int sign = -1; sign <= 1; sign += 2) {
            art->DrawBox(x + sign * (w/2 - 2) - 1, y - 7, 2, 14, ink, alpha);
            art->DrawBox(x + sign * (w/2 - 0.5f) - 0.5f, y - 5, 1, 10, ink, alpha);
        }
        art->Print(&font, x - width * sx / 2, y - 6.5f, name, -1, 0, 0, 0, sx, sy);
    }
}

struct Callout {
    int key;
    int line;
    Callout(int key = 0, int line = 0) : key(key), line(line) {}
};

Callout DiagramPosition(UIWidget *label) {
    UIRect2D r = label->getFrame();
    if (r.size.width != 167 || r.size.height != 24) return Callout();
    bool left = r.pos.x == 0;
    if (!left && r.pos.x != 467) return Callout();
    // German, French and Spanish wrap some descriptions onto a second
    // label. The sticks, D-pad, Start button and heading are fixed.
    if (r.pos.y == 140 || r.pos.y == 155)
        return Callout(left ? K_JOY9 : K_JOY10, r.pos.y == 155);
    if (r.pos.y == 175) return Callout(left ? K_JOY11 : K_JOY12, 0);
    if (left) return Callout();
    switch ((int)r.pos.y) {
    case 198: case 202: return Callout(K_JOY13, 0);
    case 213: case 217: return Callout(K_JOY13, 1);
    case 228: case 230: return Callout(K_JOY14, 0);
    case 243: return Callout(K_JOY14, 1);
    case 259: case 260: return Callout(K_JOY15, 0);
    case 274: return Callout(K_JOY15, 1);
    case 290: return Callout(K_JOY16, 0);
    case 305: return Callout(K_JOY16, 1);
    default: return Callout();
    }
}

bool DiagramTitle(UIWidget *label, str &result) {
    Callout here = DiagramPosition(label);
    if (!here.key) return false;
    UIWidget *list = label->findSibling("BindList");
    if (!list || list->m_groupId != "group_control_pc" ||
        strcmp(list->getClassname(), "UIFakkBindList")) return false;

    const char *binding = PadDiagramCommand(here.key);
    if (!binding || !*binding) {
        result = here.line ? "" : "--";
        return true;
    }
    // The retail drawing places Next on the left shoulder and Previous on
    // the right. Both shipped PC configurations bind them the other way.
    static const char *printed[] = {
        "+attackleft", "+attackright", "nextweapon", "prevweapon",
        "+attackleft", "+UseAndDown", "+moveup", "+attackright",
    };
    if (!Q_stricmp(printed[here.key - K_JOY9], binding)) return false;

    const char *lines[2] = {NULL, NULL};
    bool wraps = false;
    for (UIWidget *w = label->getParent()->getFirstChild(); w; w = w->getNextSibling()) {
        if (w->m_groupId != label->m_groupId || !w->isSubclassOf(UILabel)) continue;
        Callout other = DiagramPosition(w);
        if (!other.key) continue;
        if (other.key == here.key && other.line) wraps = true;
        if (!Q_stricmp(printed[other.key - K_JOY9], binding))
            lines[other.line] = w->getTitle();
    }
    if (lines[0]) {
        result = lines[here.line] ? lines[here.line] : "";
        if (!wraps && lines[1]) {
            if (result.length() && result[result.length() - 1] != ' ') result += " ";
            result += lines[1];
        }
    } else if (!here.line) {
        // Use the localized Controls list for assignments absent from the
        // drawing. Never render a user's arbitrary console command as a title.
        result = static_cast<UIFakkBindList *>(list)->ActionTitle(binding);
    }
    return true;
}
}
