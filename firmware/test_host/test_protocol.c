/* Host-side unit tests for the dongle's protocol and tap engine.
 * Build: make -C firmware/test_host   (plain gcc, no ESP32 needed) */
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include "../src/ib_protocol.h"
#include "../src/ib_tap.h"

static int failures = 0;
#define CHECK(c) do { if (!(c)) { printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c); failures++; } } while (0)

static int feed_all(ib_parser_t *p, const uint8_t *buf, size_t n, ib_frame_t *out) {
    int got = 0;
    for (size_t i = 0; i < n; i++) {
        int r = ib_parser_feed(p, buf[i]);
        if (r == IB_FEED_FRAME) { *out = p->frame; got++; }
    }
    return got;
}

static void test_crc(void) {
    /* CRC-8/SMBUS check value for "123456789" is 0xF4 */
    CHECK(ib_crc8((const uint8_t *)"123456789", 9) == 0xF4);
}

static void test_gamepad_roundtrip(void) {
    ib_gamepad_t g = {IB_BTN_A | IB_BTN_RB, -32768, 32767, 1234, -1234, 1023, 512, 3, 1}, d;
    uint8_t buf[64];
    size_t n = ib_encode_gamepad(&g, buf, sizeof buf);
    CHECK(n == IB_GAMEPAD_LEN + IB_FRAME_OVERHEAD);
    ib_parser_t p; ib_frame_t f;
    ib_parser_init(&p);
    CHECK(feed_all(&p, buf, n, &f) == 1);
    CHECK(ib_decode_gamepad(&f, &d));
    CHECK(d.buttons == g.buttons && d.lx == g.lx && d.ly == g.ly && d.rx == g.rx && d.ry == g.ry);
    CHECK(d.lt == 1023 && d.rt == 512 && d.hat == 3 && d.share == 1);
}

static void test_resync_and_crc_error(void) {
    uint8_t buf[128]; size_t n = 0;
    buf[n++] = 0x00; buf[n++] = IB_SYNC0; buf[n++] = IB_SYNC0; /* noise, double sync0 */
    uint8_t pl[7] = {0x02, 0x04, 0, 0, 0, 0, 0};
    size_t m = ib_encode(IB_MSG_KEYBOARD, pl, 7, buf + n, sizeof buf - n);
    /* first frame is preceded by a stray SYNC0 that must not break resync */
    memmove(buf + n - 1, buf + n, m); n += m - 1;
    size_t bad_start = n;
    n += ib_encode(IB_MSG_KEYBOARD, pl, 7, buf + n, sizeof buf - n);
    buf[n - 1] ^= 0xFF; /* corrupt crc of 2nd frame */
    n += ib_encode(IB_MSG_RELEASE_ALL, NULL, 0, buf + n, sizeof buf - n);
    (void)bad_start;
    ib_parser_t p; ib_frame_t f; memset(&f, 0, sizeof f); ib_parser_init(&p);
    int frames = 0;
    for (size_t i = 0; i < n; i++) if (ib_parser_feed(&p, buf[i]) == IB_FEED_FRAME) { f = p.frame; frames++; }
    CHECK(frames == 2);
    CHECK(p.crc_errors == 1);
    CHECK(f.type == IB_MSG_RELEASE_ALL && f.len == 0);
}

static void test_too_long(void) {
    uint8_t bad[] = {IB_SYNC0, IB_SYNC1, 0x01, 200};
    ib_parser_t p; ib_parser_init(&p);
    int r = 0;
    for (size_t i = 0; i < sizeof bad; i++) r = ib_parser_feed(&p, bad[i]);
    CHECK(r == IB_FEED_TOO_LONG);
}

static void test_mouse_and_tap_decode(void) {
    uint8_t pl[7]; uint8_t buf[32]; ib_parser_t p; ib_frame_t f; ib_mouse_t m; ib_tap_t t;
    pl[0] = 1; pl[1] = 0x2C; pl[2] = 0x01; pl[3] = 0xD4; pl[4] = 0xFE; pl[5] = 0xFF; /* dx=300 dy=-300 wheel=-1 */
    size_t n = ib_encode(IB_MSG_MOUSE, pl, 6, buf, sizeof buf);
    ib_parser_init(&p); CHECK(feed_all(&p, buf, n, &f) == 1);
    CHECK(ib_decode_mouse(&f, &m) && m.dx == 300 && m.dy == -300 && m.wheel == -1 && m.buttons == 1);
    uint8_t tp[7] = {0x10, 0x00, 0x20, 0x00, 50, 0, IB_TAP_FLAG_HOME};
    n = ib_encode(IB_MSG_TAP, tp, 7, buf, sizeof buf);
    ib_parser_init(&p); CHECK(feed_all(&p, buf, n, &f) == 1);
    CHECK(ib_decode_tap(&f, &t) && t.x == 16 && t.y == 32 && t.hold_ms == 50 && t.flags == IB_TAP_FLAG_HOME);
}

static void test_take_step(void) {
    int32_t r = 300; int sum = 0, steps = 0;
    while (r) { sum += ib_take_step(&r, 127); steps++; }
    CHECK(sum == 300 && steps == 3);
    r = -5; CHECK(ib_take_step(&r, 127) == -5 && r == 0);
}

/* Tap engine: record emitted reports and replay them as pointer motion. */
typedef struct { int n; int x, y; int presses, releases; uint8_t last_buttons; int min_x, min_y; } rec_t;
static void rec_emit(void *ctx, uint8_t b, int8_t dx, int8_t dy) {
    rec_t *r = (rec_t *)ctx;
    r->n++;
    r->x += dx; r->y += dy;
    if (r->x < r->min_x) r->min_x = r->x;
    if (r->y < r->min_y) r->min_y = r->y;
    if ((b & 1) && !(r->last_buttons & 1)) r->presses++;
    if (!(b & 1) && (r->last_buttons & 1)) r->releases++;
    r->last_buttons = b;
}

static void test_tap_engine(void) {
    ib_tap_engine_t e; ib_tap_init(&e);
    rec_t r; memset(&r, 0, sizeof r);
    ib_tap_t t = {437, 251, 30, IB_TAP_FLAG_HOME | IB_TAP_ACTION_CLICK};
    CHECK(ib_tap_push(&e, &t));
    uint32_t now = 0;
    while (ib_tap_busy(&e) && now < 10000) { ib_tap_poll(&e, now, rec_emit, &r); now++; }
    CHECK(!ib_tap_busy(&e));
    /* homing pushes 25*127 left and up, then the move must land exactly on target */
    CHECK(r.min_x == -25 * 127 && r.min_y == -25 * 127);
    CHECK(r.x - r.min_x == 437 && r.y - r.min_y == 251);
    CHECK(r.presses == 1 && r.releases == 1);
    CHECK(e.pos_x == 437 && e.pos_y == 251);

    /* second tap without homing moves relative to the known position */
    rec_t r2; memset(&r2, 0, sizeof r2);
    ib_tap_t t2 = {100, 600, 0, IB_TAP_ACTION_CLICK};
    ib_tap_push(&e, &t2);
    while (ib_tap_busy(&e) && now < 20000) { ib_tap_poll(&e, now, rec_emit, &r2); now++; }
    CHECK(r2.x == 100 - 437 && r2.y == 600 - 251);
    CHECK(r2.presses == 1 && r2.releases == 1);

    /* down then up keeps the button held in between */
    rec_t r3; memset(&r3, 0, sizeof r3);
    ib_tap_t d = {200, 200, 0, IB_TAP_ACTION_DOWN}, u = {0, 0, 0, IB_TAP_ACTION_UP};
    ib_tap_push(&e, &d); ib_tap_push(&e, &u);
    while (ib_tap_busy(&e) && now < 30000) { ib_tap_poll(&e, now, rec_emit, &r3); now++; }
    CHECK(r3.presses == 1 && r3.releases == 1 && r3.last_buttons == 0);

    /* queue limit */
    for (int i = 0; i < IB_TAP_QUEUE; i++) CHECK(ib_tap_push(&e, &t2));
    CHECK(!ib_tap_push(&e, &t2));
    ib_tap_cancel(&e, rec_emit, &r3);
    CHECK(!ib_tap_busy(&e));
}

static void test_pacing_uniform(void) {
    ib_tap_engine_t e; ib_tap_init(&e);
    e.pos_x = 0; e.pos_y = 0;
    struct { int max_abs, min_abs, moves; } s = {0, 1000, 0};
    ib_tap_t t = {500, 50, 0, IB_TAP_ACTION_MOVE};
    ib_tap_push(&e, &t);
    rec_t r; memset(&r, 0, sizeof r);
    /* custom check: wrap emit */
    uint32_t now = 0;
    int last_x = 0;
    while (ib_tap_busy(&e) && now < 5000) {
        int before = r.x;
        ib_tap_poll(&e, now++, rec_emit, &r);
        int dx = r.x - before;
        if (dx) { int a = abs(dx); if (a > s.max_abs) s.max_abs = a; if (a < s.min_abs) s.min_abs = a; s.moves++; }
        last_x = r.x;
    }
    CHECK(last_x == 500 && r.y == 50);
    CHECK(s.moves == 50 && s.max_abs == 10 && s.min_abs == 10);
}

int main(void) {
    test_crc();
    test_gamepad_roundtrip();
    test_resync_and_crc_error();
    test_too_long();
    test_mouse_and_tap_decode();
    test_take_step();
    test_tap_engine();
    test_pacing_uniform();
    if (failures) { printf("%d check(s) failed\n", failures); return 1; }
    printf("all firmware host tests passed\n");
    return 0;
}
