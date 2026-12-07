/* HELLO.EXE - the kit's first program: text, the DOS version, and whether FUJINET.SYS is loaded
 * (it hooks INT F5, fujinet-lib's way to the FujiNet). Open Watcom, small model, real-mode DOS.
 * The IBM AT's BIOS points unused interrupts to a dummy routine in its ROM (segment F000), so
 * INT F5 is never 0: a loaded driver points it into RAM, below the video memory at A000.
 */
#include <stdio.h>
#include <dos.h>

int main(void)
{
    union REGS r;
    void (__interrupt __far *f5)(void);

    printf("Hello from DOS!\n\n");
    printf("Built with Open Watcom C for the 8086.\n");
    r.h.ah = 0x30;                              /* DOS: get version */
    intdos(&r, &r);
    printf("DOS version: %u.%02u\n", r.h.al, r.h.ah);
    f5 = _dos_getvect(0xF5);
    printf("FUJINET.SYS: %s\n", f5 && FP_SEG(f5) < 0xA000 ? "loaded (INT F5 in RAM)" : "not loaded");
    return 0;
}
