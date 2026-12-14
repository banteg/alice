// Scripted and browser gamepads use the same SDL queue as physical devices.
#include "q_shared.h"
#include "qcommon.h"
#include "gamepad.h"

static bool SDLCALL sensors(void *user, bool on) { return true; }

static SDL_JoystickID id;
static SDL_Joystick *joystick;

static bool detach(void) {
    if (joystick) SDL_CloseJoystick(joystick);
    joystick = NULL;
    bool ok = !id || SDL_DetachVirtualJoystick(id);
    id = 0;
    return ok;
}

void VirtualPadShutdown(void) {
    // SDL may already be shutting down on an error path.
    detach();
}

SDL_Joystick *VirtualPadAttach(const char *name, bool gyro) {
    PadInit();
    SDL_VirtualJoystickSensorDesc sensor = {SDL_SENSOR_GYRO, 100};
    SDL_VirtualJoystickDesc desc;
    SDL_INIT_INTERFACE(&desc);
    desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
    desc.name = name;
    desc.naxes = SDL_GAMEPAD_AXIS_COUNT;
    desc.nbuttons = SDL_GAMEPAD_BUTTON_COUNT;
    desc.nsensors = gyro ? 1 : 0;
    desc.sensors = &sensor;
    desc.SetSensorsEnabled = sensors;
    id = SDL_AttachVirtualJoystick(&desc);
    if (!id || !SDL_IsGamepad(id) || !(joystick = SDL_OpenJoystick(id))) {
        detach();
        return NULL;
    }
    return joystick;
}

void VirtualPad(const char *command) {
    bool other = !strcmp(command, "attach-other");
    bool basic = !strcmp(command, "attach-basic");
    bool nintendo = !strcmp(command, "attach-nintendo");
    if ((!strcmp(command, "attach") || other || basic || nintendo) && !id) {
        const char *name = other ? "Other test controller" : basic ? "Basic test controller" : "Alice test controller";
        if (nintendo) name = "Nintendo layout test controller";
        if (!VirtualPadAttach(name, !basic))
            Sys_Error("Attaching virtual controller: %s", SDL_GetError());
        if (nintendo) {
            // Change the printed labels, keeping the virtual joystick's physical slots.
            char *mapping = SDL_GetGamepadMappingForID(id);
            char *face = mapping ? SDL_strstr(mapping, "face:") : NULL;
            char *custom = NULL;
            if (face && SDL_strchr(face, ',')) {
                *face = 0;
                SDL_asprintf(&custom, "%sface:bayx%s", mapping, SDL_strchr(face + 1, ','));
            } else if (mapping) {
                SDL_asprintf(&custom, "%s,face:bayx,", mapping);
            }
            if (!custom || !SDL_SetGamepadMapping(id, custom))
                Sys_Error("Setting virtual controller labels: %s", SDL_GetError());
            SDL_free(custom);
            SDL_free(mapping);
        }
        return;
    }
    if (!id) Sys_Error("Expected pad attach before %s", command);
    if (!strcmp(command, "detach")) {
        if (!detach()) Sys_Error("Detaching controller: %s", SDL_GetError());
        return;
    }
    char key[32], extra;
    int value;
    float rates[3];
    if (sscanf(command, "gyro %f %f %f %c", rates, rates+1, rates+2, &extra) == 3 &&
        isfinite(rates[0]) && isfinite(rates[1]) && isfinite(rates[2]) &&
        SDL_SendJoystickVirtualSensorData(joystick, SDL_SENSOR_GYRO, SDL_GetTicksNS(), rates, 3)) return;
    if (sscanf(command, "%31s %6d %c", key, &value, &extra) == 2) {
        SDL_GamepadAxis axis = SDL_GetGamepadAxisFromString(key);
        SDL_GamepadButton button = SDL_GetGamepadButtonFromString(key);
        if (axis != SDL_GAMEPAD_AXIS_INVALID && value >= -32768 && value <= 32767 &&
            SDL_SetJoystickVirtualAxis(joystick, axis, (Sint16)value)) return;
        if (button != SDL_GAMEPAD_BUTTON_INVALID && (value == 0 || value == 1) &&
            SDL_SetJoystickVirtualButton(joystick, button, value != 0)) return;
    }
    Sys_Error("Invalid virtual controller input: %s (%s)", command, SDL_GetError());
}
