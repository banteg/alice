// Measure a stationary controller on request. Use new SDL sensor events for
// calibration so a stalled sensor cannot look like a perfectly still pad.
#include "q_shared.h"
#include "client.h"
#include "gamepad.h"

static SDL_Gamepad *controller;
static cvar_t *enabled, *sensitivity, *persist;
static cvar_t *profiles[8];
static char identity[41];
static float bias[3], rate[3];
static float pending_dt;
static bool sensor_on, have_rate;
static Uint32 updated;
static gyro_status_t status;
static Uint32 since, first_sample, last_sample;
static unsigned samples;
static double mean[3], variance[3];

static void report(gyro_status_t next) {
    static const char *messages[] = {
        "Idle", "Set the controller down", "Calibrated", "Movement detected",
        "No gyroscope", "Calibration interrupted", "Calibration cleared"
    };
    status = next;
    since = Sys_Milliseconds();
    Com_Printf("Gyro: %s\n", messages[next]);
}

static int profile(void) {
    for (int i = 0; i < SDL_arraysize(profiles); ++i) {
        const char *entry = profiles[i]->string;
        if (!strncmp(entry, identity, 40) && entry[40] == ' ') return i;
    }
    return -1;
}

static void remember(void) {
    if (!persist->integer) return;
    // Keep the most recently calibrated pads, including those disconnected
    // when the engine rewrites the profile. Never store the raw serial.
    int i = profile();
    if (i < 0) {
        for (i = 0; i + 1 < SDL_arraysize(profiles); ++i)
            if (!strcmp(profiles[i]->string, "-")) break;
    }
    for (; i > 0; --i) Cvar_Set(profiles[i]->name, profiles[i - 1]->string);
    Cvar_Set(profiles[0]->name, va("%s %.7f %.7f %.7f", identity, bias[0], bias[1], bias[2]));
}

void GyroConnect(SDL_Gamepad *pad, SDL_JoystickID device) {
    controller = pad;
    SDL_zeroa(bias);
    sensor_on = false;
    have_rate = false;
    const char *serial = SDL_GetGamepadSerial(pad);
    SDL_GUIDToString(SDL_GetGamepadGUIDForID(device), identity, sizeof(identity));
    SDL_snprintf(identity + 32, 9, "%08x", serial ? SDL_crc32(0, serial, strlen(serial)) : 0);
    int i = profile();
    if (!persist->integer || i < 0) return;
    float saved[3];
    char extra;
    if (sscanf(profiles[i]->string + 41, "%f %f %f %c", saved, saved + 1, saved + 2, &extra) != 3) return;
    for (int axis = 0; axis < 3; ++axis) {
        if (!isfinite(saved[axis]) || fabsf(saved[axis]) > 0.12f) return;
    }
    SDL_memcpy(bias, saved, sizeof(bias));
    Com_Printf("Gyro: Restored calibration\n");
}

void GyroDisconnect(void) {
    if (status == GYRO_STILL) report(GYRO_INTERRUPTED);
    controller = NULL;
    sensor_on = false;
    pending_dt = 0;
}

static void calibrate(void) {
    if (!controller || !SDL_GamepadHasSensor(controller, SDL_SENSOR_GYRO) ||
        (!sensor_on && !SDL_SetGamepadSensorEnabled(controller, SDL_SENSOR_GYRO, true))) {
        report(GYRO_UNAVAILABLE);
        return;
    }
    sensor_on = true;
    samples = 0;
    SDL_zeroa(mean);
    SDL_zeroa(variance);
    report(GYRO_STILL);
}

static void clear_calibration(void) {
    if (!controller) {
        report(GYRO_UNAVAILABLE);
        return;
    }
    SDL_zeroa(bias);
    int i = profile();
    if (i >= 0) Cvar_Set(profiles[i]->name, "-");
    report(GYRO_CLEARED);
}

void GyroRegister(void) {
    enabled = Cvar_Get("joy_gyro", "0", CVAR_ARCHIVE);
    sensitivity = Cvar_Get("joy_gyroSensitivity", "1", CVAR_ARCHIVE);
    persist = Cvar_Get("joy_gyroPersist", "1", CVAR_ARCHIVE);
    for (int i = 0; i < SDL_arraysize(profiles); ++i)
        profiles[i] = Cvar_Get(va("joy_gyroBias%d", i), "-", CVAR_ARCHIVE);
    Cmd_AddCommand("joy_calibrate", calibrate);
    Cmd_AddCommand("joy_clearCalibration", clear_calibration);
}

void GyroSample(const SDL_GamepadSensorEvent *event) {
    if (!sensor_on || event->sensor != SDL_SENSOR_GYRO) return;
    updated = Sys_Milliseconds();
    have_rate = true;
    SDL_memcpy(rate, event->data, sizeof(rate));
    if (status != GYRO_STILL) return;
    Uint32 elapsed = updated - since;
    if (elapsed < 1000) return; // Give the player time to put it down.
    if (!samples) first_sample = elapsed;
    last_sample = elapsed;
    ++samples;
    for (int i = 0; i < 3; ++i) {
        double sample = rate[i];
        if (!isfinite(sample) || fabs(sample) > 0.12) {
            report(GYRO_MOVED);
            return;
        }
        double delta = sample - mean[i];
        mean[i] += delta / samples;
        variance[i] += delta * (sample - mean[i]);
    }
}

static void finish(Uint32 elapsed) {
    if (samples < 20 || last_sample - first_sample < 1500 || elapsed - last_sample > 250) {
        report(GYRO_INTERRUPTED);
        return;
    }
    for (int i = 0; i < 3; ++i) {
        if (variance[i] > samples * 0.008 * 0.008) {
            report(GYRO_MOVED);
            return;
        }
    }
    for (int i = 0; i < 3; ++i) bias[i] = (float)mean[i];
    remember();
    report(GYRO_OK);
}

void GyroFrame(bool focus, bool playing, float dt) {
    pending_dt = 0;
    Uint32 elapsed = (Uint32)Sys_Milliseconds() - since;
    if (status == GYRO_STILL) {
        if (!focus) report(GYRO_INTERRUPTED);
        else if (elapsed >= 3000) finish(elapsed);
    } else if (elapsed >= 2500) status = GYRO_IDLE;
    if (!controller) return;
    bool need = focus && (status == GYRO_STILL || (playing && enabled->integer));
    if (need != sensor_on && SDL_GamepadHasSensor(controller, SDL_SENSOR_GYRO) &&
        SDL_SetGamepadSensorEnabled(controller, SDL_SENSOR_GYRO, need)) {
        sensor_on = need;
        have_rate = false;
    }
    if (sensor_on && need && status != GYRO_STILL) pending_dt = dt;
}

// InputFrame enables the sensor before SDL delivers the current events.
// Consume the interval once, alongside mouse and stick look in CL_CreateCmd.
// This also puts all three inputs under the same pitch limit.
void GyroMove(void) {
    float dt = pending_dt;
    pending_dt = 0;
    // A cold sensor reports zero before its first sample. Subtracting the
    // saved offset from that value, or reusing a stalled reading, turns Alice.
    if (!dt || !sensor_on || !enabled->integer || status == GYRO_STILL ||
        !have_rate || (Uint32)Sys_Milliseconds() - updated >= 500) return;
    float factor = dt * (180.0f / SDL_PI_F) * SDL_clamp(sensitivity->value, 0.0f, 8.0f);
    float yaw = rate[1] - bias[1], pitch = rate[0] - bias[0];
    if (isfinite(yaw) && fabsf(yaw) > 0.025f) cl.viewangles[YAW] += yaw * factor;
    if (isfinite(pitch) && fabsf(pitch) > 0.025f) cl.viewangles[PITCH] -= pitch * factor;
}

gyro_status_t GyroStatus(void) { return status; }
