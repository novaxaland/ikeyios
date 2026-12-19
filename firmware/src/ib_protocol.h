/*
 * iPhone Bridge - serial protocol shared by the laptop app and the dongle.
 * Plain C, no Arduino dependencies, so it can be unit-tested on a PC.
 *
 * Frame layout (all multi-byte fields little-endian):
 *   0xA5 0x5A | type (1) | len (1) | payload (len) | crc8 (1)
 * crc8 = CRC-8 (poly 0x07, init 0x00) over type, len and payload.
 *
 * SPDX-License-Identifier: MIT
 */
#ifndef IB_PROTOCOL_H
#define IB_PROTOCOL_H

#include <stdint.h>
#include <stddef.h>

#ifdef __cplusplus
extern "C" {
#endif

#define IB_SYNC0 0xA5
#define IB_SYNC1 0x5A
#define IB_MAX_PAYLOAD 32
#define IB_FRAME_OVERHEAD 5 /* sync0 sync1 type len crc */

enum ib_msg_type {
    IB_MSG_GAMEPAD     = 0x01, /* ib_gamepad_t, 16 bytes                        */
    IB_MSG_KEYBOARD    = 0x02, /* ib_keyboard_t, 7 bytes                        */
    IB_MSG_MOUSE       = 0x03, /* ib_mouse_t, 6 bytes                           */
    IB_MSG_TAP         = 0x04, /* ib_tap_t, 7 bytes                             */
    IB_MSG_MODE        = 0x05, /* 1 byte: ib_mode, dongle saves it and reboots  */
    IB_MSG_PING        = 0x06, /* 0..4 bytes, echoed back as "@IB PONG <hex>"   */
    IB_MSG_RELEASE_ALL = 0x07, /* 0 bytes: release every key/button/stick       */
    IB_MSG_TAP_CONFIG  = 0x08  /* ib_tap_config_t, 3 bytes                      */
};

enum ib_mode {
    IB_MODE_XBOX_BLE = 0, /* Bluetooth LE, pretends to be an Xbox Series controller */
    IB_MODE_KBM_BLE  = 1, /* Bluetooth LE keyboard + mouse                            */
    IB_MODE_KBM_USB  = 2, /* USB keyboard + mouse (ESP32-S3 native USB port)         */
    IB_MODE_COUNT    = 3
};

/* Xbox button bits (match the Xbox Series BLE HID report). */
#define IB_BTN_A      0x0001
#define IB_BTN_B      0x0002
#define IB_BTN_X      0x0008
#define IB_BTN_Y      0x0010
#define IB_BTN_LB     0x0040
#define IB_BTN_RB     0x0080
#define IB_BTN_VIEW   0x0400
#define IB_BTN_MENU   0x0800
#define IB_BTN_HOME   0x1000
#define IB_BTN_LS     0x2000
#define IB_BTN_RS     0x4000

/* D-pad / hat values (0 = released, 1 = north, clockwise to 8 = north-west). */
#define IB_HAT_NONE 0

#define IB_TRIGGER_MAX 1023

typedef struct {
    uint16_t buttons;  /* IB_BTN_* bits                         */
    int16_t  lx, ly;   /* left stick, -32768..32767, +y = down  */
    int16_t  rx, ry;   /* right stick                           */
    uint16_t lt, rt;   /* triggers 0..1023                      */
    uint8_t  hat;      /* 0..8                                  */
    uint8_t  share;    /* 0/1, the Share button                 */
} ib_gamepad_t;
#define IB_GAMEPAD_LEN 16

typedef struct {
    uint8_t modifiers; /* USB HID modifier bits */
    uint8_t keys[6];   /* USB HID usage codes, 0 = empty */
} ib_keyboard_t;
#define IB_KEYBOARD_LEN 7

typedef struct {
    uint8_t buttons;   /* bit0 left, bit1 right, bit2 middle */
    int16_t dx, dy;    /* relative movement, any size; dongle splits it */
    int8_t  wheel;
} ib_mouse_t;
#define IB_MOUSE_LEN 6

#define IB_TAP_FLAG_HOME    0x01 /* drive pointer to top-left corner first */
#define IB_TAP_ACTION_MASK  0x06
#define IB_TAP_ACTION_CLICK 0x00 /* move, press, hold, release */
#define IB_TAP_ACTION_DOWN  0x02 /* move, press and keep pressed */
#define IB_TAP_ACTION_UP    0x04 /* release only (no move) */
#define IB_TAP_ACTION_MOVE  0x06 /* move only */

typedef struct {
    uint16_t x, y;     /* target in pointer counts from the top-left corner */
    uint16_t hold_ms;  /* how long the click stays down (CLICK action)     */
    uint8_t  flags;    /* IB_TAP_FLAG_* | IB_TAP_ACTION_*                   */
} ib_tap_t;
#define IB_TAP_LEN 7

typedef struct {
    uint8_t step;        /* counts per paced mouse report (1..127), default 10 */
    uint8_t interval_ms; /* ms between paced reports, default 8               */
    uint8_t home_reports;/* reports of -127 used for homing per axis, def. 25 */
} ib_tap_config_t;
#define IB_TAP_CONFIG_LEN 3

typedef struct {
    uint8_t type;
    uint8_t len;
    uint8_t payload[IB_MAX_PAYLOAD];
} ib_frame_t;

typedef struct {
    uint8_t state;
    uint8_t idx;
    ib_frame_t frame;
    uint32_t crc_errors;
    uint32_t frames_ok;
} ib_parser_t;

enum ib_feed_result { IB_FEED_NONE = 0, IB_FEED_FRAME = 1, IB_FEED_CRC_ERROR = -1, IB_FEED_TOO_LONG = -2 };

uint8_t ib_crc8(const uint8_t *data, size_t len);
uint8_t ib_crc8_update(uint8_t crc, uint8_t byte);

void ib_parser_init(ib_parser_t *p);
/* Feed one byte. Returns IB_FEED_FRAME when p->frame holds a complete, valid frame. */
int ib_parser_feed(ib_parser_t *p, uint8_t byte);

/* Encode a frame into out (needs len + IB_FRAME_OVERHEAD bytes). Returns bytes written or 0. */
size_t ib_encode(uint8_t type, const uint8_t *payload, uint8_t len, uint8_t *out, size_t out_size);

int ib_decode_gamepad(const ib_frame_t *f, ib_gamepad_t *out);
int ib_decode_keyboard(const ib_frame_t *f, ib_keyboard_t *out);
int ib_decode_mouse(const ib_frame_t *f, ib_mouse_t *out);
int ib_decode_tap(const ib_frame_t *f, ib_tap_t *out);
int ib_decode_tap_config(const ib_frame_t *f, ib_tap_config_t *out);

size_t ib_encode_gamepad(const ib_gamepad_t *g, uint8_t *out, size_t out_size);

/* Split a large relative move into int8 steps: returns the next step and updates *remaining. */
int8_t ib_take_step(int32_t *remaining, int8_t max_step);

#ifdef __cplusplus
}
#endif

#endif /* IB_PROTOCOL_H */
