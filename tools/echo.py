#!/usr/bin/env python3
"""A TCP echo server for samples/nettest.c: sends back what it gets, logs each connection.

    tools/echo.py [PORT]        default 6800, listens on 127.0.0.1 (FujiNet-PC runs here)
"""
import socket
import sys
import threading


def serve(conn, addr):
    print("connect", addr, flush=True)
    with conn:
        while True:
            data = conn.recv(1024)
            if not data:
                break
            print("echo", data, flush=True)
            conn.sendall(data)
    print("closed", addr, flush=True)


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 6800
    s = socket.socket()
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(("127.0.0.1", port))
    s.listen(4)
    print("echo server on 127.0.0.1:%d" % port, flush=True)
    while True:
        conn, addr = s.accept()
        threading.Thread(target=serve, args=(conn, addr), daemon=True).start()


if __name__ == "__main__":
    main()
