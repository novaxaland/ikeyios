/*
 * Tap engine: turns "tap at (x, y)" commands into a paced stream of relative
 * mouse reports. iOS AssistiveTouch shows a pointer for a connected mouse and
 * a click acts as a tap, so a known pointer position lets us "touch" a point.
 *
 * The pointer has no absolute position on iOS, so the engine first drives it
 * into the top-left corner (homing), then moves it with equal-sized reports so
 * iOS pointer acceleration stays constant and the distance stays predictable.
 * Plain C, host-testable. SPDX-License-Identifier: MIT
 */
#ifndef IB_TAP_H
#define IB_TAP_H

#include "ib_protocol.h"

#ifdef __cplusplus
extern "C" {
#endif

#define IB_TAP_QUEUE 8

typedef void (*ib_mouse_emit_fn)(void *ctx, uint8_t buttons, int8_t dx, int8_t dy);

typedef struct {
    ib_tap_config_t cfg;
    ib_tap_t queue[IB_TAP_QUEUE];
    uint8_t head, count;
    uint8_t state;
    ib_tap_t cur;
    int32_t start_x, start_y, target_dx, target_dy;
    uint16_t steps_total, steps_done;
    uint8_t home_left;
    uint32_t next_ms;
    int32_t pos_x, pos_y; /* pointer estimate in counts from top-left; -1 = unknown */
    uint8_t buttons;
} ib_tap_engine_t;

void ib_tap_init(ib_tap_engine_t *e);
void ib_tap_set_config(ib_tap_engine_t *e, const ib_tap_config_t *cfg);
int  ib_tap_push(ib_tap_engine_t *e, const ib_tap_t *t); /* 0 when the queue is full */
int  ib_tap_busy(const ib_tap_engine_t *e);
void ib_tap_poll(ib_tap_engine_t *e, uint32_t now_ms, ib_mouse_emit_fn emit, void *ctx);
void ib_tap_cancel(ib_tap_engine_t *e, ib_mouse_emit_fn emit, void *ctx);

#ifdef __cplusplus
}
#endif
#endif
