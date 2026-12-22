/* The PC's machine layer: the rp_ calls of retro_platform.h, through DOS (text) and the BIOS
 * (screen mode, keyboard). DOS scrolls by itself. */
#include <stdio.h>
#include <dos.h>
#include <bios.h>
#include "retro_platform.h"

unsigned char rp_init(void)
{
    rp_clear();
    return RP_OK | RP_NO_NETWORK;       /* no network calls in this start; fujinet-lib adds them */
}

void rp_exit(void)
{
    /* nothing to undo: DOS goes on in the same text mode */
}

void rp_clear(void)
{
    union REGS r;

    r.h.ah = 0x00;
    r.h.al = 0x03;                      /* 80x25 colour text: also clears the screen */
    int86(0x10, &r, &r);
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
