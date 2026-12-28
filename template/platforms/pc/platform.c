/* The PC's machine layer: the rp_ calls of retro_platform.h, through DOS (text) and the BIOS
 * (screen mode, keyboard). DOS scrolls by itself. */
#include <stdio.h>
#include <stdlib.h>
#include <conio.h>
#include <dos.h>
#include <bios.h>
#include "retro_platform.h"

/* The cursor keys and SPACE as a joystick: the BIOS tells which keys were typed, not which are held.
   So look at each scan code before the BIOS gets it (INT 9, bit 7 = let go). */
static volatile unsigned char held;     /* bits 0-3 up, down, left, right, bit 4 SPACE */
static void (__interrupt __far *old_int9)();

static void __interrupt __far key_seen(void)
{
    unsigned char c = inp(0x60), bit = 0;

    switch (c & 0x7F) {
    case 0x48: bit = 0x01; break;
    case 0x50: bit = 0x02; break;
    case 0x4B: bit = 0x04; break;
    case 0x4D: bit = 0x08; break;
    case 0x39: bit = 0x10; break;
    }
    if (c & 0x80)
        held &= ~bit;
    else
        held |= bit;
    _chain_intr(old_int9);
}

/* CTRL + C would end the program and leave INT 9 pointing at it: do nothing instead (DOS puts its
   own INT 23h back when a program ends) */
static void __interrupt __far ctrl_c(void)
{
}

static void restore(void)
{
    if (old_int9) {
        _dos_setvect(9, old_int9);
        old_int9 = 0;
    }
}

unsigned char rp_init(void)
{
    old_int9 = _dos_getvect(9);
    _dos_setvect(0x23, ctrl_c);
    _dos_setvect(9, key_seen);
    atexit(restore);
    rp_clear();
    return RP_OK | RP_NO_NETWORK;       /* no network calls in this start; fujinet-lib adds them */
}

static void cursor(unsigned int lines);

void rp_exit(void)
{
    cursor(0x0607);
    restore();                          /* the keyboard; DOS goes on in the same text mode */
}

static void cursor(unsigned int lines)  /* first and last line; bit 13: none */
{
    union REGS r;

    r.h.ah = 0x01;
    r.w.cx = lines;
    int86(0x10, &r, &r);
}

void rp_clear(void)
{
    union REGS r;

    r.h.ah = 0x00;
    r.h.al = 0x03;                      /* 80x25 colour text: also clears the screen */
    int86(0x10, &r, &r);
    cursor(0x2000);
}

void rp_print(const char *s)
{
    fputs(s, stdout);                   /* '\n' becomes CR LF */
    fflush(stdout);
}

/* the BIOS's key word (scan code high, character low) -> the codes of retro_platform.h */
static unsigned char key_code(unsigned int k)
{
    unsigned char c = k & 0xFF, scan = k >> 8;

    if (c == 0 || c == 0xE0) {          /* a key without a character: by its scan code */
        switch (scan) {
        case 0x48: return RP_KEY_UP;
        case 0x50: return RP_KEY_DOWN;
        case 0x4B: return RP_KEY_LEFT;
        case 0x4D: return RP_KEY_RIGHT;
        case 0x53: return RP_KEY_DEL;   /* Del */
        }
        return RP_KEY_NONE;
    }
    if (c >= 'a' && c <= 'z')
        return c - 'a' + 'A';
    return c;                           /* Backspace 8, Enter 13, Esc 27 already */
}

unsigned char rp_key(void)
{
    unsigned char k;

    while (_bios_keybrd(_KEYBRD_READY)) {
        k = key_code(_bios_keybrd(_KEYBRD_READ));
        if (k != RP_KEY_NONE)
            return k;
    }
    return RP_KEY_NONE;
}

unsigned char rp_wait_key(void)
{
    unsigned char k;

    do
        k = key_code(_bios_keybrd(_KEYBRD_READ));
    while (k == RP_KEY_NONE);           /* F keys and the like: wait on */
    return k;
}

static unsigned char attribute = 0x0F;

void rp_colour(unsigned char c)
{
    static const unsigned char attributes[6] = { 0x0F, 0x0C, 0x0A, 0x0E, 0x0B, 0x0D };  /* bright, on black */

    attribute = attributes[c];
}

/* CGA's characters are in a ROM: the pictures become signs of the PC's own character set (code page 437)
   that suit this game */
static unsigned char signs[128];

void rp_shape(char code, const unsigned char *bits)
{
    static const char from[] = "<%>)#([*]'^+&=";
    static const unsigned char to[] = { 0x11, 0x02, 0x10, ')', 0x0F, '(', 0xAE, 0x08, 0xAF, 0x07, 0x1E, 0xFE, 0xDB, 0xB1 };
    unsigned char i;

    (void)bits;
    for (i = 0; from[i]; ++i)
        if (from[i] == code)
            signs[code] = to[i];
}

/* straight into the screen memory: no cursor, no scrolling */
void rp_text(unsigned char row, unsigned char col, const char *s, unsigned char width)
{
    unsigned int seg = *(unsigned int __far *)MK_FP(0x40, 0x63) == 0x3B4 ? 0xB000 : 0xB800;
    unsigned char __far *p;
    unsigned char c;

    if (row >= RP_ROWS)
        return;
    p = MK_FP(seg, ((unsigned int)row * RP_COLS + col) * 2);
    for (; width && col < RP_COLS; --width, ++col) {
        c = *s ? *s++ : ' ';
        *p++ = c < 128 && signs[c] ? signs[c] : c;
        *p++ = attribute;
    }
}

static unsigned int period(unsigned char note)  /* an octave up is half of it */
{
    static const unsigned int periods[12] = {   /* C2 to B2 */
        18243, 17219, 16252, 15340, 14479, 13667, 12899, 12175, 11492, 10847, 10238, 9664 };
    unsigned char octave = 0;

    for (note -= RP_TONE_LOW; note >= 12; note -= 12)
        ++octave;
    return periods[note] >> octave;
}

/* the loudspeaker, driven by the timer chip's channel 2. It has no noise: a wild tone at every call */
void rp_tone(unsigned char note)
{
    static unsigned char playing;
    static unsigned int wild = 1;
    unsigned int p;

    if (note == playing && note != RP_NOISE)
        return;
    playing = note;
    if (!note) {
        outp(0x61, inp(0x61) & ~3);
        return;
    }
    if (note == RP_NOISE) {
        wild = wild * 25173 + 13849;
        p = 3000 + (wild >> 3);
    } else
        p = period(note);
    outp(0x43, 0xB6);
    outp(0x42, p & 0xFF);
    outp(0x42, p >> 8);
    outp(0x61, inp(0x61) | 3);
}

/* the BIOS timer at 0040:006C, 18.2 ticks a second: back to 0 at midnight, after 1800B0h ticks */
unsigned int rp_clock(void)
{
    static unsigned long last;
    static unsigned int days;
    unsigned long t;

    _disable();
    t = *(volatile unsigned long __far *)MK_FP(0x40, 0x6C);
    _enable();
    if (t < last)
        days += 0x00B0;
    last = t;
    return (unsigned int)t + days;
}

/* The game port: write anything to 201h, then bits 0 (x) and 1 (y) stay 1 for a time that grows
   with the stick's position. The first call measures the centre; without a joystick the bits never
   fall. */
static void game_port(unsigned int *x, unsigned int *y)
{
    unsigned int n = 0;
    unsigned char v;

    *x = *y = 0;
    _disable();
    outp(0x201, 0);
    do {
        v = inp(0x201);
        if (v & 1) ++*x;
        if (v & 2) ++*y;
    } while ((v & 3) && ++n < 3000);
    _enable();
}

static unsigned char have_joystick = 2;         /* 2 = not looked yet */

static unsigned char game_stick(void)
{
    static unsigned int x0, y0;
    unsigned int x, y;

    if (!have_joystick)
        return 0;
    game_port(&x, &y);
    if (have_joystick == 2) {
        x0 = x;
        y0 = y;
        have_joystick = x > 5 && x < 2900 && y > 5 && y < 2900;
        return 0;
    }
    if (y < y0 / 2) return RP_KEY_UP;
    if (y > y0 + y0 / 2) return RP_KEY_DOWN;
    if (x < x0 / 2) return RP_KEY_LEFT;
    if (x > x0 + x0 / 2) return RP_KEY_RIGHT;
    return 0;
}

unsigned char rp_stick(void)
{
    unsigned char j = game_stick();

    if (j)
        return j;
    j = held;
    if (j & 1) return RP_KEY_UP;
    if (j & 2) return RP_KEY_DOWN;
    if (j & 4) return RP_KEY_LEFT;
    if (j & 8) return RP_KEY_RIGHT;
    return 0;
}

unsigned char rp_fire(void)
{
    if (have_joystick == 2)
        game_stick();
    return (held & 0x10) != 0 || (have_joystick && !(inp(0x201) & 0x10));
}
