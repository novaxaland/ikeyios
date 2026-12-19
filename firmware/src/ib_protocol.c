/* SPDX-License-Identifier: MIT */
#include "ib_protocol.h"
#include <string.h>

enum { ST_SYNC0 = 0, ST_SYNC1, ST_TYPE, ST_LEN, ST_PAYLOAD, ST_CRC };

uint8_t ib_crc8_update(uint8_t crc, uint8_t byte) {
    crc ^= byte;
    for (int i = 0; i < 8; i++)
        crc = (crc & 0x80) ? (uint8_t)((crc << 1) ^ 0x07) : (uint8_t)(crc << 1);
    return crc;
}

uint8_t ib_crc8(const uint8_t *data, size_t len) {
    uint8_t crc = 0;
    for (size_t i = 0; i < len; i++) crc = ib_crc8_update(crc, data[i]);
    return crc;
}

void ib_parser_init(ib_parser_t *p) { memset(p, 0, sizeof(*p)); }

int ib_parser_feed(ib_parser_t *p, uint8_t b) {
    switch (p->state) {
    case ST_SYNC0:
        if (b == IB_SYNC0) p->state = ST_SYNC1;
        return IB_FEED_NONE;
    case ST_SYNC1:
        if (b == IB_SYNC1) p->state = ST_TYPE;
        else p->state = (b == IB_SYNC0) ? ST_SYNC1 : ST_SYNC0;
        return IB_FEED_NONE;
    case ST_TYPE:
        p->frame.type = b;
        p->state = ST_LEN;
        return IB_FEED_NONE;
    case ST_LEN:
        if (b > IB_MAX_PAYLOAD) { p->state = ST_SYNC0; return IB_FEED_TOO_LONG; }
        p->frame.len = b;
        p->idx = 0;
        p->state = b ? ST_PAYLOAD : ST_CRC;
        return IB_FEED_NONE;
    case ST_PAYLOAD:
        p->frame.payload[p->idx++] = b;
        if (p->idx >= p->frame.len) p->state = ST_CRC;
        return IB_FEED_NONE;
    case ST_CRC: {
        uint8_t crc = ib_crc8_update(0, p->frame.type);
        crc = ib_crc8_update(crc, p->frame.len);
        for (uint8_t i = 0; i < p->frame.len; i++) crc = ib_crc8_update(crc, p->frame.payload[i]);
        p->state = ST_SYNC0;
        if (crc != b) { p->crc_errors++; return IB_FEED_CRC_ERROR; }
        p->frames_ok++;
        return IB_FEED_FRAME;
    }
    default:
        p->state = ST_SYNC0;
        return IB_FEED_NONE;
    }
}

size_t ib_encode(uint8_t type, const uint8_t *payload, uint8_t len, uint8_t *out, size_t out_size) {
    if (len > IB_MAX_PAYLOAD || out_size < (size_t)len + IB_FRAME_OVERHEAD) return 0;
    out[0] = IB_SYNC0;
    out[1] = IB_SYNC1;
    out[2] = type;
    out[3] = len;
    if (len) memcpy(out + 4, payload, len);
    out[4 + len] = ib_crc8(out + 2, (size_t)len + 2);
    return (size_t)len + IB_FRAME_OVERHEAD;
}

static uint16_t rd16(const uint8_t *p) { return (uint16_t)(p[0] | (p[1] << 8)); }
static void wr16(uint8_t *p, uint16_t v) { p[0] = (uint8_t)(v & 0xFF); p[1] = (uint8_t)(v >> 8); }

int ib_decode_gamepad(const ib_frame_t *f, ib_gamepad_t *g) {
    if (f->type != IB_MSG_GAMEPAD || f->len < IB_GAMEPAD_LEN) return 0;
    const uint8_t *p = f->payload;
    g->buttons = rd16(p);
    g->lx = (int16_t)rd16(p + 2);
    g->ly = (int16_t)rd16(p + 4);
    g->rx = (int16_t)rd16(p + 6);
    g->ry = (int16_t)rd16(p + 8);
    g->lt = rd16(p + 10);
    g->rt = rd16(p + 12);
    g->hat = p[14];
    g->share = p[15];
    if (g->lt > IB_TRIGGER_MAX) g->lt = IB_TRIGGER_MAX;
    if (g->rt > IB_TRIGGER_MAX) g->rt = IB_TRIGGER_MAX;
    if (g->hat > 8) g->hat = 0;
    return 1;
}

size_t ib_encode_gamepad(const ib_gamepad_t *g, uint8_t *out, size_t out_size) {
    uint8_t p[IB_GAMEPAD_LEN];
    wr16(p, g->buttons);
    wr16(p + 2, (uint16_t)g->lx);
    wr16(p + 4, (uint16_t)g->ly);
    wr16(p + 6, (uint16_t)g->rx);
    wr16(p + 8, (uint16_t)g->ry);
    wr16(p + 10, g->lt);
    wr16(p + 12, g->rt);
    p[14] = g->hat;
    p[15] = g->share;
    return ib_encode(IB_MSG_GAMEPAD, p, IB_GAMEPAD_LEN, out, out_size);
}

int ib_decode_keyboard(const ib_frame_t *f, ib_keyboard_t *k) {
    if (f->type != IB_MSG_KEYBOARD || f->len < IB_KEYBOARD_LEN) return 0;
    k->modifiers = f->payload[0];
    memcpy(k->keys, f->payload + 1, 6);
    return 1;
}

int ib_decode_mouse(const ib_frame_t *f, ib_mouse_t *m) {
    if (f->type != IB_MSG_MOUSE || f->len < IB_MOUSE_LEN) return 0;
    m->buttons = f->payload[0];
    m->dx = (int16_t)rd16(f->payload + 1);
    m->dy = (int16_t)rd16(f->payload + 3);
    m->wheel = (int8_t)f->payload[5];
    return 1;
}

int ib_decode_tap(const ib_frame_t *f, ib_tap_t *t) {
    if (f->type != IB_MSG_TAP || f->len < IB_TAP_LEN) return 0;
    t->x = rd16(f->payload);
    t->y = rd16(f->payload + 2);
    t->hold_ms = rd16(f->payload + 4);
    t->flags = f->payload[6];
    return 1;
}

int ib_decode_tap_config(const ib_frame_t *f, ib_tap_config_t *c) {
    if (f->type != IB_MSG_TAP_CONFIG || f->len < IB_TAP_CONFIG_LEN) return 0;
    c->step = f->payload[0];
    c->interval_ms = f->payload[1];
    c->home_reports = f->payload[2];
    if (c->step == 0 || c->step > 127) c->step = 10;
    if (c->interval_ms == 0) c->interval_ms = 8;
    if (c->home_reports == 0) c->home_reports = 25;
    return 1;
}

int8_t ib_take_step(int32_t *remaining, int8_t max_step) {
    if (max_step <= 0) max_step = 127;
    int32_t r = *remaining;
    int32_t s = r > max_step ? max_step : (r < -max_step ? -max_step : r);
    *remaining = r - s;
    return (int8_t)s;
}
