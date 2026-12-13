"""Transport layer: one capture API on top of USB-UART or Ethernet/TCP."""

from __future__ import annotations

import socket
import threading
import time
from dataclasses import dataclass

import numpy as np

from . import protocol as P


class TransportError(RuntimeError):
    pass


@dataclass
class CaptureResult:
    counts: np.ndarray
    fs_mhz: float
    elapsed_s: float
    transport: str

    @property
    def volts(self) -> np.ndarray:
        return P.counts_to_volts(self.counts)

    @property
    def time_ns(self) -> np.ndarray:
        return P.time_axis_ns(len(self.counts), self.fs_mhz)


class BaseTransport:
    label = "?"

    def __init__(self):
        self._open = False

    # -- lifecycle -----------------------------------------------------------
    def open(self) -> None:
        raise NotImplementedError

    def close(self) -> None:
        raise NotImplementedError

    @property
    def is_open(self) -> bool:
        return self._open

    # -- data ----------------------------------------------------------------
    def capture(self, req: P.CaptureRequest, stop: threading.Event | None = None) -> CaptureResult:
        raise NotImplementedError

    def identify(self, timeout: float = 2.0) -> str:
        return f"{self.label}"

    def buffer_words(self) -> int:
        """How much data is sitting in the board buffer right now (-1 = unknown)."""
        return -1


# --------------------------------------------------------------------- serial
class SerialTransport(BaseTransport):
    """Legacy USB-UART link, bit-compatible with the existing firmware."""

    label = "串口"

    def __init__(self, port: str, baud: int = 115200, read_timeout: float = 20.0):
        super().__init__()
        self.port = port
        self.baud = baud
        self.read_timeout = read_timeout
        self._ser = None

    def open(self) -> None:
        import serial  # pyserial
        try:
            # serial_for_url also accepts 'loop://', which is handy for tests
            self._ser = serial.serial_for_url(self.port, baudrate=self.baud, timeout=0.05)
        except Exception as exc:                      # noqa: BLE001
            raise TransportError(f"打开 {self.port} 失败: {exc}") from exc
        self._ser.reset_input_buffer()
        self._ser.reset_output_buffer()
        self._open = True

    def close(self) -> None:
        if self._ser is not None:
            try:
                self._ser.close()
            finally:
                self._ser = None
        self._open = False

    def identify(self, timeout: float = 2.0) -> str:
        return f"串口 {self.port} @ {self.baud}"

    def buffer_words(self) -> int:
        if not self._open:
            return -1
        return self._ser.in_waiting // 2

    def capture(self, req: P.CaptureRequest, stop=None) -> CaptureResult:
        if not self._open:
            raise TransportError("串口未打开")
        req.validate()
        t0 = time.perf_counter()

        # the firmware expects params on every iteration of its main loop
        self._ser.write(P.serial_set_params(req.freq_mhz, req.n_samples))
        self._ser.write(P.serial_trigger(req.trigger, req.threshold_counts))

        want = req.n_samples * 2
        buf = bytearray()
        deadline = time.perf_counter() + self.read_timeout
        while len(buf) < want:
            if stop is not None and stop.is_set():
                raise TransportError("用户取消")
            chunk = self._ser.read(min(4096, want - len(buf)))
            if chunk:
                buf += chunk
            elif time.perf_counter() > deadline:
                raise TransportError(
                    f"超时：只收到 {len(buf)}/{want} 字节（外部触发模式下请确认已触发）"
                )
        return CaptureResult(
            counts=P.decode_serial_payload(bytes(buf)),
            fs_mhz=float(req.freq_mhz),
            elapsed_s=time.perf_counter() - t0,
            transport=self.label,
        )


# ------------------------------------------------------------------ ethernet
def _recv_exactly(sock: socket.socket, n: int, stop=None) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        if stop is not None and stop.is_set():
            raise TransportError("用户取消")
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise TransportError("对端关闭了连接")
        buf += chunk
    return bytes(buf)


class TcpTransport(BaseTransport):
    """Framed Ethernet link (see protocol.encode_request / encode_response)."""

    label = "以太网"

    def __init__(self, host: str, port: int = P.DEFAULT_TCP_PORT,
                 connect_timeout: float = 3.0, read_timeout: float = 20.0):
        super().__init__()
        self.host = host
        self.port = port
        self.connect_timeout = connect_timeout
        self.read_timeout = read_timeout
        self._sock: socket.socket | None = None

    def open(self) -> None:
        try:
            sock = socket.create_connection((self.host, self.port), timeout=self.connect_timeout)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            sock.settimeout(self.read_timeout)
        except OSError as exc:
            raise TransportError(f"连接 {self.host}:{self.port} 失败: {exc}") from exc
        self._sock = sock
        self._open = True

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            finally:
                self._sock = None
        self._open = False

    def identify(self, timeout: float = 2.0) -> str:
        if not self._open:
            return f"以太网 {self.host}:{self.port}（未连接）"
        try:
            self._sock.settimeout(timeout)
            req = P.CaptureRequest(freq_mhz=1, n_samples=2, trigger=P.TRIG_NONE)
            self._sock.sendall(P.encode_request(req, cmd=P.CMD_IDENTIFY))
            hdr = _recv_exactly(self._sock, P.RSP_SIZE)
            status, n, _fs, nbytes = P.decode_response(hdr)
            payload = _recv_exactly(self._sock, nbytes) if nbytes else b""
            return payload.decode("ascii", "replace") if status == 0 else P.STATUS_TEXT.get(status, "?")
        except OSError as exc:
            return f"识别失败: {exc}"
        finally:
            self._sock.settimeout(self.read_timeout)

    def buffer_words(self) -> int:
        """CMD_STATUS round trip: how many 32-bit words the DMA has landed."""
        if not self._open:
            return -1
        try:
            self._sock.settimeout(2.0)
            req = P.CaptureRequest(freq_mhz=1, n_samples=2, trigger=P.TRIG_NONE)
            self._sock.sendall(P.encode_request(req, cmd=P.CMD_STATUS))
            status, n_words, _fs, _nb = P.decode_response(_recv_exactly(self._sock, P.RSP_SIZE))
        except (OSError, P.ProtocolError, TransportError):
            return -1
        finally:
            self._sock.settimeout(self.read_timeout)
        return n_words if status == 0 else -1

    def capture(self, req: P.CaptureRequest, stop=None) -> CaptureResult:
        if not self._open:
            raise TransportError("网络未连接")
        req.validate()
        t0 = time.perf_counter()
        try:
            self._sock.sendall(P.encode_request(req))
            hdr = _recv_exactly(self._sock, P.RSP_SIZE, stop)
            status, nsamples, fs_khz, nbytes = P.decode_response(hdr)
            if status != 0:
                raise TransportError(f"板卡返回错误: {P.STATUS_TEXT.get(status, status)}")
            if nbytes != nsamples * 2:
                raise TransportError(f"响应长度不一致: {nbytes} != {nsamples * 2}")
            payload = _recv_exactly(self._sock, nbytes, stop)
        except socket.timeout as exc:
            raise TransportError("网络读取超时") from exc
        except OSError as exc:
            raise TransportError(f"网络错误: {exc}") from exc
        return CaptureResult(
            counts=np.frombuffer(payload, dtype="<u2").astype(np.uint16),
            fs_mhz=(fs_khz / 1000.0) if fs_khz else float(req.freq_mhz),
            elapsed_s=time.perf_counter() - t0,
            transport=self.label,
        )
