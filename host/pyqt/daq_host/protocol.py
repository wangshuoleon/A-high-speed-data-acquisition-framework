"""Wire protocol of the high-speed DAQ frame.

Two transports are supported and they deliberately do NOT share framing:

* Serial (legacy, must stay bit-compatible with the existing firmware)
      host -> board : u8 freq_mhz, u16le n_bytes, u8 trigger, u16le arg
      board -> host : n_bytes bytes; each 32-bit FIFO word is sent as
                      (w>>16, w>>24, w>>0, w>>8), i.e. the *first* sample
                      comes out as a little-endian uint16 first.
      So the payload is just '<u2' all the way through.

* Ethernet (new, framed, self-describing)
      16-byte request, 16-byte response header, then a u16 payload.

Both end up as a numpy uint16 array in sample order.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

import numpy as np

# --------------------------------------------------------------------- analog
ADC_BITS = 12
ADC_FULL_SCALE = 1 << ADC_BITS          # 4096 counts
ADC_SPAN_V = 10.0                       # 0 .. 4095  ->  -5 .. +5 V
ADC_OFFSET_V = 5.0

# --------------------------------------------------------------------- framing
MAGIC = b"DQ"
PROTO_VERSION = 1
DEFAULT_TCP_PORT = 5001

CMD_CAPTURE = 0x01
CMD_IDENTIFY = 0x02
CMD_STOP = 0x03
CMD_STATUS = 0x04

#: the MMCM/mux on the carrier can only divide 500 MHz by multiples of 1/8
BASE_FREQUENCY_MHZ = 500.0
DIVIDER_QUANTUM = 0.125

#: request: magic, ver, cmd, freq_mhz, n_samples, trigger, rsvd, threshold, rsvd2
_REQ = struct.Struct("<2sBBHIBBHH")
#: response: magic, ver, status, n_samples, fs_khz, payload_bytes
_RSP = struct.Struct("<2sBBIII")

REQ_SIZE = _REQ.size                    # 16
RSP_SIZE = _RSP.size                    # 16

# --------------------------------------------------------------------- trigger
TRIG_NONE = 0
TRIG_GT = 1
TRIG_LT = 2
TRIG_IMM = 3
TRIG_EXT = 4

TRIGGER_LABELS = [
    ("立即触发", TRIG_IMM),
    ("外部硬件触发", TRIG_EXT),
    ("ADC 高于阈值", TRIG_GT),
    ("ADC 低于阈值", TRIG_LT),
]

#: status codes of the Ethernet response
STATUS_TEXT = {
    0: "ok",
    1: "参数非法",
    2: "DMA 启动失败",
    3: "采集超时",
    4: "忙",
    5: "未知命令",
}


class ProtocolError(RuntimeError):
    pass


def counts_to_volts(counts: np.ndarray) -> np.ndarray:
    """Raw ADC counts -> volts, same mapping as the MATLAB app (x*10/4096-5)."""
    return counts.astype(np.float64) * (ADC_SPAN_V / ADC_FULL_SCALE) - ADC_OFFSET_V


def volts_to_counts(volts: float) -> int:
    counts = int(round((float(volts) + ADC_OFFSET_V) * ADC_FULL_SCALE / ADC_SPAN_V))
    return max(0, min(ADC_FULL_SCALE - 1, counts))


def time_axis_ns(n_samples: int, fs_mhz: float) -> np.ndarray:
    """Sample index -> nanoseconds, matching the MATLAB time vector."""
    if fs_mhz <= 0:
        return np.arange(n_samples, dtype=np.float64)
    return np.arange(n_samples, dtype=np.float64) / float(fs_mhz) * 1000.0


def derive_frequency(requested_mhz: float) -> tuple[float, float]:
    """Mirror of the MATLAB divider arithmetic: f_real = 500 / divider.

    The divider can only move in steps of 1/8, so the hardware never hits the
    requested frequency exactly; the GUI shows both numbers.
    """
    requested = max(1e-6, float(requested_mhz))
    ratio = BASE_FREQUENCY_MHZ / requested
    whole = np.floor(ratio)
    frac = np.floor((ratio - whole) / DIVIDER_QUANTUM) * DIVIDER_QUANTUM
    divider = whole + frac
    if divider < 1.0:
        divider = 1.0
    return BASE_FREQUENCY_MHZ / divider, divider


# ------------------------------------------------------------------ serial cmds
def serial_set_params(freq_mhz: int, n_samples: int) -> bytes:
    """u8 clock in MHz + u16le record length in bytes (the firmware wants bytes)."""
    n_bytes = int(n_samples) * 2
    if not 0 < n_bytes <= 0xFFFF:
        raise ProtocolError("记录长度必须是 2..32766 字节（1..16383 个采样）")
    return struct.pack("<BH", int(freq_mhz) & 0xFF, n_bytes)


def serial_trigger(mode: int, threshold_counts: int = 0) -> bytes:
    """u8 mode + u16le argument.  Only the level triggers carry a threshold."""
    arg = 0
    if mode in (TRIG_GT, TRIG_LT):
        arg = int(threshold_counts) & 0xFFFF
    return struct.pack("<BH", int(mode) & 0xFF, arg)


def decode_serial_payload(payload: bytes) -> np.ndarray:
    """The firmware's byte order already is sample order for '<u2'."""
    usable = len(payload) & ~1
    if usable == 0:
        return np.empty(0, dtype=np.uint16)
    return np.frombuffer(payload[:usable], dtype="<u2").astype(np.uint16)


# ---------------------------------------------------------------- ethernet cmds
@dataclass
class CaptureRequest:
    freq_mhz: int
    n_samples: int
    trigger: int = TRIG_IMM
    threshold_counts: int = 0

    def validate(self) -> None:
        if not 1 <= self.freq_mhz <= 255:
            raise ProtocolError("采样时钟必须在 1..255 MHz")
        if not 2 <= self.n_samples <= 32768:
            raise ProtocolError("采样深度必须在 2..32768")
        if self.n_samples & 1:
            raise ProtocolError("采样深度必须是偶数（一个 32 位字装两个采样）")


def encode_request(req: CaptureRequest, cmd: int = CMD_CAPTURE) -> bytes:
    return _REQ.pack(
        MAGIC,
        PROTO_VERSION,
        cmd & 0xFF,
        int(req.freq_mhz) & 0xFFFF,
        int(req.n_samples),
        int(req.trigger) & 0xFF,
        0,
        int(req.threshold_counts) & 0xFFFF,
        0,
    )


def decode_request(buf: bytes):
    if len(buf) != REQ_SIZE:
        raise ProtocolError(f"请求长度 {len(buf)} != {REQ_SIZE}")
    magic, ver, cmd, freq, n, trig, _rsvd, thr, _rsvd2 = _REQ.unpack(buf)
    if magic != MAGIC:
        raise ProtocolError("请求 magic 不匹配")
    if ver != PROTO_VERSION:
        raise ProtocolError(f"协议版本 {ver} 不支持")
    req = CaptureRequest(freq_mhz=freq, n_samples=n, trigger=trig, threshold_counts=thr)
    return cmd, req


def encode_response(status: int, n_samples: int, fs_khz: int, n_bytes: int) -> bytes:
    return _RSP.pack(MAGIC, PROTO_VERSION, status & 0xFF, int(n_samples), int(fs_khz), int(n_bytes))


def decode_response(buf: bytes):
    if len(buf) != RSP_SIZE:
        raise ProtocolError(f"响应长度 {len(buf)} != {RSP_SIZE}")
    magic, ver, status, n_samples, fs_khz, n_bytes = _RSP.unpack(buf)
    if magic != MAGIC:
        raise ProtocolError("响应 magic 不匹配")
    if ver != PROTO_VERSION:
        raise ProtocolError(f"协议版本 {ver} 不支持")
    return status, n_samples, fs_khz, n_bytes
