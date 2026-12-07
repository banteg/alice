#ifndef ALICE_COMPAT_H
#define ALICE_COMPAT_H
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>
#include <math.h>
#include <strings.h>
#include <string.h>
#include <ctype.h>
#include <time.h>
#include "random.h"
#if defined(_WIN32)
#define ALICE_EXPORT __declspec(dllexport)
#else
#define __cdecl
#define __stdcall
#define __declspec(x)
#define _stricmp strcasecmp
#define _strnicmp strncasecmp
#define _snprintf snprintf
#define _vsnprintf vsnprintf
#define ALICE_EXPORT __attribute__((visibility("default")))
#endif
#endif
