/* Reads raw frame bytes on stdin (as produced by the Python app) and prints what
 * the dongle's parser decodes. Used by desktop/tests/test_cross_language.py. */
#include <stdio.h>
#include "../src/ib_protocol.h"

int main(void) {
    ib_parser_t p;
    ib_parser_init(&p);
    int c;
    while ((c = getchar()) != EOF) {
        if (ib_parser_feed(&p, (uint8_t)c) != IB_FEED_FRAME) continue;
        const ib_frame_t *f = &p.frame;
        ib_gamepad_t g; ib_keyboard_t k; ib_mouse_t m; ib_tap_t t; ib_tap_config_t tc;
        if (ib_decode_gamepad(f, &g))
            printf("GAMEPAD %u %d %d %d %d %u %u %u %u\n", g.buttons, g.lx, g.ly, g.rx, g.ry, g.lt, g.rt, g.hat, g.share);
        else if (ib_decode_keyboard(f, &k))
            printf("KEYBOARD %u %u %u %u %u %u %u\n", k.modifiers, k.keys[0], k.keys[1], k.keys[2], k.keys[3], k.keys[4], k.keys[5]);
        else if (ib_decode_mouse(f, &m))
            printf("MOUSE %u %d %d %d\n", m.buttons, m.dx, m.dy, m.wheel);
        else if (ib_decode_tap(f, &t))
            printf("TAP %u %u %u %u\n", t.x, t.y, t.hold_ms, t.flags);
        else if (ib_decode_tap_config(f, &tc))
            printf("TAPCFG %u %u %u\n", tc.step, tc.interval_ms, tc.home_reports);
        else
            printf("OTHER %u %u\n", f->type, f->len);
    }
    printf("CRC_ERRORS %lu\n", (unsigned long)p.crc_errors);
    return 0;
}
