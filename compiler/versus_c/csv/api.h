#pragma once
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#ifdef GOOSE
#include "go.h"
#else
typedef struct { uint8_t *data; int64_t len; } sl_u8;
typedef struct { uint32_t *data; int64_t len; } sl_u32;
typedef struct { uint64_t *data; int64_t len; } sl_u64;
#ifdef __cplusplus
extern "C" {
#endif
uint64_t parse(sl_u8 input);
#ifdef __cplusplus
}
#endif
#endif
#ifdef __cplusplus
extern "C"
#endif
void publish(sl_u8 bytes, sl_u32 cuts, sl_u64 rows);
