"""Headless end-to-end check of the PyQt host.

Runs the real window against daq_host.mock_daq (no hardware), captures two
frames, exports CSV/NPZ/PNG and screenshots the window.

    python tools/smoke_test.py [--out DIR] [--offscreen]

The window is never shown; on Windows the native platform plugin still renders
correctly, which keeps CJK labels in the screenshot.  Pass --offscreen only on
a machine without a desktop (text will come out as empty boxes).
"""

from __future__ import annotations

import os
import sys

if "--offscreen" in sys.argv:
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
from PyQt5 import QtCore, QtWidgets

from daq_host import protocol as P
from daq_host.mainwindow import MainWindow
from daq_host.mock_daq import MockBoard

PASS = 0
FAIL = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  PASS  {name} {detail}")
    else:
        FAIL += 1
        print(f"  FAIL  {name} {detail}")


def wait_for(predicate, timeout_ms: int, app) -> bool:
    deadline = QtCore.QElapsedTimer()
    deadline.start()
    while deadline.elapsed() < timeout_ms:
        app.processEvents(QtCore.QEventLoop.AllEvents, 50)
        if predicate():
            return True
        QtCore.QThread.msleep(20)
    return predicate()


def main() -> int:
    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_smoke_out")
    if "--out" in sys.argv:
        out_dir = sys.argv[sys.argv.index("--out") + 1]
    os.makedirs(out_dir, exist_ok=True)

    print("== protocol ==")
    req = P.CaptureRequest(freq_mhz=25, n_samples=512, trigger=P.TRIG_GT, threshold_counts=2048)
    raw = P.encode_request(req)
    check("request is 16 B", len(raw) == P.REQ_SIZE)
    cmd, back = P.decode_request(raw)
    check("request round trip", (cmd, back.freq_mhz, back.n_samples, back.trigger, back.threshold_counts)
          == (P.CMD_CAPTURE, 25, 512, P.TRIG_GT, 2048))
    rsp = P.encode_response(0, 512, 25000, 1024)
    st, n, fs, nb = P.decode_response(rsp)
    check("response round trip", (st, n, fs, nb) == (0, 512, 25000, 1024))
    check("serial params", P.serial_set_params(25, 512) == bytes([25, 0x00, 0x04]))
    check("serial trigger gt", P.serial_trigger(P.TRIG_GT, 2048) == bytes([1, 0x00, 0x08]))
    check("serial trigger imm", P.serial_trigger(P.TRIG_IMM) == bytes([3, 0, 0]))

    actual, div = P.derive_frequency(5.0)
    check("5 MHz is exact", abs(actual - 5.0) < 1e-9, f"div={div}")
    actual7, div7 = P.derive_frequency(7.0)
    check("7 MHz snaps to 1/8 divider", abs(div7 - 71.375) < 1e-9, f"f={actual7:.4f}")
    check("volts mapping", abs(P.counts_to_volts(np.array([0, 2048, 4095]))[1]) < 1e-9)

    # firmware byte order: word = {first, second} sent as >>16 >>24 >>0 >>8
    s = np.array([0x1234, 0xABCD], dtype=np.uint16)
    word = (int(s[0]) << 16) | int(s[1])
    payload = bytes([(word >> 16) & 0xFF, (word >> 24) & 0xFF, (word >> 0) & 0xFF, (word >> 8) & 0xFF])
    got = P.decode_serial_payload(payload)
    check("uart byte order keeps sample order", got.tolist() == s.tolist(), str(got.tolist()))

    print("== window ==")
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
    board = MockBoard(port=0).start_background()
    host, port = board.address[0], board.address[1]
    print(f"  mock board on {host}:{port}")

    win = MainWindow()
    win.resize(1120, 700)
    win.cmb_mode.setCurrentIndex(1)
    win.edit_host.setText(host)
    win.spin_port.setValue(port)
    win.spin_depth.setValue(2048)
    win.spin_freq.setValue(10.0)
    win._on_connect_clicked()
    check("connected", win._transport is not None and win._transport.is_open)
    check("identify", "MOCK" in win.txt_log.toPlainText())

    win._start_capture(P.TRIG_IMM)
    ok = wait_for(lambda: win._worker is None and win._last is not None, 20000, app)
    check("immediate capture finished", ok)
    res = win._last
    check("frame length", res is not None and len(res.counts) == 2048,
          f"{0 if res is None else len(res.counts)}")
    if res is not None:
        check("counts in range", int(res.counts.min()) >= 0 and int(res.counts.max()) <= 4095)
        check("volts rejected dc", abs(float(res.volts.mean())) < 5.0)

    win.cmb_edge.setCurrentText(">")
    win.spin_thr.setValue(1.0)
    win._start_capture(P.TRIG_GT)
    ok = wait_for(lambda: win._worker is None, 20000, app)
    check("threshold capture finished", ok and win._last is not None)
    if win._last is not None:
        thr = P.volts_to_counts(1.0)
        check("record starts at the requested edge", int(win._last.counts[0]) >= thr,
              f"first={int(win._last.counts[0])} thr={thr}")

    win._on_check_buffer()
    check("buffer query", "缓冲状态" in win.lbl_buffer.text(), win.lbl_buffer.text())

    print("== export ==")
    win._write_export(os.path.join(out_dir, "capture.csv"), "")
    win._write_export(os.path.join(out_dir, "capture.npz"), "")
    win._write_export(os.path.join(out_dir, "capture.png"), "PNG (*.png)")
    for name in ("capture.csv", "capture.npz", "capture.png"):
        p = os.path.join(out_dir, name)
        check(f"{name} written", os.path.exists(p) and os.path.getsize(p) > 200,
              f"{os.path.getsize(p) if os.path.exists(p) else 0} B")
    data = np.load(os.path.join(out_dir, "capture.npz"))
    check("npz keeps counts", data["counts"].shape == (2048,))
    csv_first = open(os.path.join(out_dir, "capture.csv"), encoding="utf-8").read().splitlines()[-1]
    check("csv has 3 columns", csv_first.count(",") == 2, csv_first)

    shot = os.path.join(out_dir, "window.png")
    win.grab().save(shot)
    check("screenshot", os.path.getsize(shot) > 20000, f"{os.path.getsize(shot)} B")

    win.tabs.setCurrentIndex(0)
    win.grab().save(os.path.join(out_dir, "window_connection.png"))

    win._on_disconnect_clicked()
    check("disconnected", win._transport is None)
    board.stop()

    print(f"\nRESULT: {PASS} passed, {FAIL} failed   (artifacts in {out_dir})")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
