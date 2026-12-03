"""Small real programs that run inside the lab's network namespaces. Standard library only.

  lab_node.py echo                 UDP echo responder (the latency probes answer from here)
  lab_node.py app                  echo + traffic sink: answers uplink traffic with a downlink stream
  lab_node.py ue SLICE_NO APP_IP   traffic through the UE tunnel with a slowly varying load
"""

import math
import random
import select
import socket
import struct
import sys
import threading
import time

ECHO_PORT = 7007
TRAFFIC_PORT = 7008
PAYLOAD = 1200
STEP_S = 0.01
# slice number -> (downlink Mbit/s, uplink Mbit/s) at load 1.0
BASE_RATE = {1: (30.0, 10.0), 2: (8.0, 3.0), 3: (2.0, 1.0)}
HEADER = struct.Struct("!f")  # requested downlink rate, Mbit/s


def echo() -> None:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("0.0.0.0", ECHO_PORT))
    while True:
        data, peer = s.recvfrom(2048)
        try:
            s.sendto(data, peer)
        except OSError:
            pass


class Pacer:
    """Turns a bit rate into whole packets per time step, carrying the remainder."""

    def __init__(self) -> None:
        self.carry = 0.0

    def packets(self, mbit_s: float, elapsed_s: float) -> int:
        self.carry += mbit_s * 1e6 * elapsed_s / 8 / PAYLOAD
        n = int(self.carry)
        self.carry -= n
        return min(n, 200)


def app() -> None:
    threading.Thread(target=echo, daemon=True).start()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.bind(("0.0.0.0", TRAFFIC_PORT))
    s.setblocking(False)
    clients: dict[tuple, list] = {}  # peer -> [rate, last_seen, pacer]
    body = b"\0" * PAYLOAD
    last = time.monotonic()
    while True:
        select.select([s], [], [], STEP_S)
        now = time.monotonic()
        while True:
            try:
                data, peer = s.recvfrom(2048)
            except OSError:
                break
            if len(data) >= HEADER.size:
                state = clients.setdefault(peer, [0.0, now, Pacer()])
                state[0] = min(200.0, max(0.0, HEADER.unpack_from(data)[0]))
                state[1] = now
        elapsed = now - last
        if elapsed >= STEP_S:
            last = now
            for peer, state in list(clients.items()):
                if now - state[1] > 3:
                    del clients[peer]
                    continue
                for _ in range(state[2].packets(state[0], min(elapsed, 0.1))):
                    try:
                        s.sendto(body, peer)
                    except OSError:
                        break


def ue(slice_no: int, app_ip: str) -> None:
    dl, ul = BASE_RATE[slice_no]
    rng = random.Random()
    pacer, ar = Pacer(), 0.0
    sock: socket.socket | None = None
    last = time.monotonic()
    next_noise, next_keepalive = last, last
    load = 1.0
    while True:
        time.sleep(STEP_S)
        now = time.monotonic()
        elapsed, last = now - last, now
        if now >= next_noise:  # same shape as the simulator's load: slow wave plus AR(1) noise
            next_noise = now + 5
            ar = 0.85 * ar + rng.gauss(0.0, 0.03)
            wave = 0.12 * math.sin(2 * math.pi * time.time() / 600 + slice_no * 1.7)
            load = max(0.6, min(1.5, 1.0 + wave + ar))
        try:
            if sock is None:
                sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                sock.connect((app_ip, TRAFFIC_PORT))
                sock.setblocking(False)
            n = pacer.packets(ul * load, min(elapsed, 0.1))
            if n == 0 and now >= next_keepalive:
                n = 1
            if n:
                next_keepalive = now + 0.5
            packet = HEADER.pack(dl * load).ljust(PAYLOAD, b"\0")
            for _ in range(n):
                sock.send(packet)
            while True:
                sock.recv(2048)
        except BlockingIOError:
            pass
        except OSError:
            sock = None  # tunnel not there (yet): try again
            time.sleep(1)


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "echo"
    if mode == "app":
        app()
    elif mode == "ue":
        ue(int(sys.argv[2]), sys.argv[3])
    else:
        echo()
