"""A fake Zynq board so the GUI can be exercised without hardware.

    python -m daq_host.mock_daq --port 5001

It speaks the same framed protocol as the firmware in AXI_DMA.sdk/daq and
synthesises a plausible waveform, so every button in the window can be tested
end to end on a laptop.
"""

from __future__ import annotations

import argparse
import socket
import socketserver
import threading
import time

import numpy as np

from . import protocol as P


def synth_waveform(n_samples: int, fs_mhz: float, trigger: int, threshold: int) -> np.ndarray:
    fs_hz = max(1.0, fs_mhz * 1e6)
    t = np.arange(n_samples) / fs_hz
    tone = 0.9 * fs_mhz * 1e6 * 0.31                      # well below Nyquist
    volts = 1.2 * np.sin(2 * np.pi * tone * t)
    volts += 0.35 * np.sin(2 * np.pi * tone * 3.0 * t + 0.7)
    volts += 0.02 * np.random.standard_normal(n_samples)
    if trigger == P.TRIG_GT:
        volts += 0.0
    counts = np.clip(np.round((volts + 5.0) * (4096 / 10.0)), 0, 4095).astype(np.uint16)
    if trigger in (P.TRIG_GT, P.TRIG_LT):
        # make the record genuinely start on the requested edge
        idx = np.argmax(counts >= threshold) if trigger == P.TRIG_GT else np.argmax(counts <= threshold)
        counts = np.roll(counts, -int(idx))
    return counts


class _Handler(socketserver.BaseRequestHandler):
    def handle(self) -> None:                             # noqa: D102
        sock: socket.socket = self.request
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        while True:
            buf = _read_exactly(sock, P.REQ_SIZE)
            if buf is None:
                return
            try:
                cmd, req = P.decode_request(buf)
            except P.ProtocolError:
                sock.sendall(P.encode_response(1, 0, 0, 0))
                continue
            self.server.requests.append(buf)              # type: ignore[attr-defined]

            if cmd == P.CMD_IDENTIFY:
                ident = b"MOCK-ZYNQ-7020 12bit 1024x32b FIFO".ljust(0)
                sock.sendall(P.encode_response(0, 0, 0, len(ident)) + ident)
            elif cmd == P.CMD_STATUS:
                pending = self.server.pending_words            # type: ignore[attr-defined]
                sock.sendall(P.encode_response(0, pending, 0, 0))
            elif cmd == P.CMD_STOP:
                sock.sendall(P.encode_response(0, 0, 0, 0))
            elif cmd == P.CMD_CAPTURE:
                if req.n_samples & 1 or req.n_samples > 32768:
                    sock.sendall(P.encode_response(1, 0, 0, 0))
                    continue
                if req.trigger == P.TRIG_EXT:
                    time.sleep(self.server.trigger_delay)      # type: ignore[attr-defined]
                counts = synth_waveform(req.n_samples, req.freq_mhz, req.trigger, req.threshold_counts)
                payload = counts.astype("<u2").tobytes()
                sock.sendall(P.encode_response(0, len(counts), int(req.freq_mhz * 1000), len(payload)))
                sock.sendall(payload)
            else:
                sock.sendall(P.encode_response(5, 0, 0, 0))


def _read_exactly(sock: socket.socket, n: int) -> bytes | None:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            return None
        buf += chunk
    return bytes(buf)


class MockBoard(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, host="127.0.0.1", port=P.DEFAULT_TCP_PORT, trigger_delay=0.4):
        super().__init__((host, port), _Handler)
        self.requests: list[bytes] = []
        self.pending_words = 0
        self.trigger_delay = trigger_delay
        self._thread: threading.Thread | None = None

    @property
    def address(self):
        return self.server_address

    def start_background(self) -> "MockBoard":
        self._thread = threading.Thread(target=self.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self.shutdown()
        self.server_close()


def main() -> None:
    ap = argparse.ArgumentParser(description="fake DAQ board")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=P.DEFAULT_TCP_PORT)
    ap.add_argument("--trigger-delay", type=float, default=0.4)
    args = ap.parse_args()
    board = MockBoard(args.host, args.port, args.trigger_delay)
    print(f"mock DAQ board listening on {args.host}:{board.address[1]}")
    try:
        board.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")


if __name__ == "__main__":
    main()
