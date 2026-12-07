/* NETTEST.EXE - a TCP connection through the FujiNet: fujinet-lib's network calls (INT F5,
 * FUJINET.SYS, COM1) to FujiNet-PC, which makes the connection. Sends a line to the kit's echo
 * server (tools/echo.py, port 6800 on the computer FujiNet-PC runs on) and prints the answer.
 *
 *   NETTEST                       N:TCP://127.0.0.1:6800/
 *   NETTEST N:TCP://host:port/    another server
 */
#include <stdio.h>
#include <string.h>
#include <time.h>
#include "fujinet-network.h"

int main(int argc, char **argv)
{
    const char *spec = argc > 1 ? argv[1] : "N:TCP://127.0.0.1:6800/";
    static const char line[] = "HELLO FROM DOS\r\n";
    static char buf[128];
    uint16_t bw;
    uint8_t conn, err;
    int16_t n;
    clock_t t0;

    printf("NETTEST: %s\n", spec);
    if (network_init() != FN_ERR_OK) {
        printf("no FujiNet (FUJINET.SYS loaded?)\n");
        return 1;
    }
    if (network_open(spec, OPEN_MODE_RW, OPEN_TRANS_NONE) != FN_ERR_OK) {
        printf("open failed\n");
        return 1;
    }
    printf("open OK, sending: %s", line);
    network_write(spec, line, sizeof line - 1);
    for (t0 = clock(); clock() - t0 < 5 * CLOCKS_PER_SEC; ) {
        network_status(spec, &bw, &conn, &err);
        if (bw) {
            n = network_read(spec, buf, bw < sizeof buf - 1 ? bw : sizeof buf - 1);
            if (n > 0) {
                buf[n] = 0;
                printf("answer: %s", buf);
                break;
            }
        }
    }
    if (clock() - t0 >= 5 * CLOCKS_PER_SEC)
        printf("no answer within 5 s\n");
    network_close(spec);
    printf("closed\n");
    return 0;
}
