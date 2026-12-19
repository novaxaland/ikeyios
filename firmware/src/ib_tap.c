/* SPDX-License-Identifier: MIT */
#include "ib_tap.h"
#include <string.h>
#include <stdlib.h>

enum { T_IDLE = 0, T_HOME_X, T_HOME_Y, T_MOVE, T_HOLD };

static int time_reached(uint32_t now, uint32_t t) { return (int32_t)(now - t) >= 0; }

void ib_tap_init(ib_tap_engine_t *e) {
    memset(e, 0, sizeof(*e));
    e->cfg.step = 10;
    e->cfg.interval_ms = 8;
    e->cfg.home_reports = 25;
    e->pos_x = e->pos_y = -1;
}

void ib_tap_set_config(ib_tap_engine_t *e, const ib_tap_config_t *cfg) { e->cfg = *cfg; }

int ib_tap_push(ib_tap_engine_t *e, const ib_tap_t *t) {
    if (e->count >= IB_TAP_QUEUE) return 0;
    e->queue[(e->head + e->count) % IB_TAP_QUEUE] = *t;
    e->count++;
    return 1;
}

int ib_tap_busy(const ib_tap_engine_t *e) { return e->state != T_IDLE || e->count > 0; }

static void begin_move(ib_tap_engine_t *e) {
    e->start_x = e->pos_x < 0 ? 0 : e->pos_x;
    e->start_y = e->pos_y < 0 ? 0 : e->pos_y;
    e->target_dx = (int32_t)e->cur.x - e->start_x;
    e->target_dy = (int32_t)e->cur.y - e->start_y;
    int32_t m = abs(e->target_dx) > abs(e->target_dy) ? abs(e->target_dx) : abs(e->target_dy);
    uint8_t step = e->cfg.step ? e->cfg.step : 10;
    e->steps_total = (uint16_t)((m + step - 1) / step);
    e->steps_done = 0;
    e->state = T_MOVE;
}

static void finish_action(ib_tap_engine_t *e, uint32_t now, ib_mouse_emit_fn emit, void *ctx) {
    uint8_t action = e->cur.flags & IB_TAP_ACTION_MASK;
    if (action == IB_TAP_ACTION_CLICK) {
        e->buttons |= 1;
        emit(ctx, e->buttons, 0, 0);
        e->next_ms = now + (e->cur.hold_ms ? e->cur.hold_ms : 40);
        e->state = T_HOLD;
        return;
    }
    if (action == IB_TAP_ACTION_DOWN) {
        e->buttons |= 1;
        emit(ctx, e->buttons, 0, 0);
    }
    e->state = T_IDLE;
    e->next_ms = now + e->cfg.interval_ms;
}

void ib_tap_poll(ib_tap_engine_t *e, uint32_t now, ib_mouse_emit_fn emit, void *ctx) {
    if (e->state == T_IDLE) {
        if (!e->count || !time_reached(now, e->next_ms)) return;
        e->cur = e->queue[e->head];
        e->head = (uint8_t)((e->head + 1) % IB_TAP_QUEUE);
        e->count--;
        uint8_t action = e->cur.flags & IB_TAP_ACTION_MASK;
        if (action == IB_TAP_ACTION_UP) {
            e->buttons &= (uint8_t)~1u;
            emit(ctx, e->buttons, 0, 0);
            e->next_ms = now + e->cfg.interval_ms;
            return;
        }
        if ((e->cur.flags & IB_TAP_FLAG_HOME) || e->pos_x < 0) {
            e->home_left = e->cfg.home_reports;
            e->state = T_HOME_X;
        } else {
            begin_move(e);
        }
        e->next_ms = now;
    }
    if (!time_reached(now, e->next_ms)) return;

    switch (e->state) {
    case T_HOME_X: /* horizontal first: a vertical push at the top edge opens Control Center */
        emit(ctx, e->buttons, -127, 0);
        if (--e->home_left == 0) { e->home_left = e->cfg.home_reports; e->state = T_HOME_Y; }
        e->next_ms = now + e->cfg.interval_ms;
        break;
    case T_HOME_Y:
        emit(ctx, e->buttons, 0, -127);
        if (--e->home_left == 0) { e->pos_x = 0; e->pos_y = 0; begin_move(e); }
        e->next_ms = now + e->cfg.interval_ms;
        break;
    case T_MOVE:
        if (e->steps_done >= e->steps_total) { finish_action(e, now, emit, ctx); break; }
        {
            uint16_t i = (uint16_t)(e->steps_done + 1);
            int32_t want_x = e->start_x + (e->target_dx * (int32_t)i) / (int32_t)e->steps_total;
            int32_t want_y = e->start_y + (e->target_dy * (int32_t)i) / (int32_t)e->steps_total;
            int8_t dx = (int8_t)(want_x - e->pos_x);
            int8_t dy = (int8_t)(want_y - e->pos_y);
            emit(ctx, e->buttons, dx, dy);
            e->pos_x = want_x;
            e->pos_y = want_y;
            e->steps_done = i;
        }
        e->next_ms = now + e->cfg.interval_ms;
        break;
    case T_HOLD:
        e->buttons &= (uint8_t)~1u;
        emit(ctx, e->buttons, 0, 0);
        e->state = T_IDLE;
        e->next_ms = now + e->cfg.interval_ms;
        break;
    default:
        e->state = T_IDLE;
    }
}

void ib_tap_cancel(ib_tap_engine_t *e, ib_mouse_emit_fn emit, void *ctx) {
    e->count = 0;
    e->state = T_IDLE;
    if (e->buttons) { e->buttons = 0; if (emit) emit(ctx, 0, 0, 0); }
    e->pos_x = e->pos_y = -1;
}
