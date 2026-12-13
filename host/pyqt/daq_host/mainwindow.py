"""PyQt5 replacement for high_speed_daq.mlapp.

Same job as the MATLAB app (pick a link, set the sampling clock and record
length, trigger, plot), but with two transports and no MATLAB runtime:

    * 串口   -- the legacy USB-UART protocol, byte-for-byte unchanged
    * 以太网 -- framed request/response over TCP (see protocol.py)
"""

from __future__ import annotations

import datetime as dt
import os
import threading
import time

import numpy as np
from PyQt5 import QtCore, QtGui, QtWidgets

from . import protocol as P
from .plot import WaveformView
from .transport import BaseTransport, CaptureResult, SerialTransport, TcpTransport, TransportError

APP_NAME = "High Speed DAQ"
APP_VERSION = "2.0"


# --------------------------------------------------------------------- worker
class CaptureWorker(QtCore.QThread):
    """One blocking capture, run off the GUI thread."""

    ok = QtCore.pyqtSignal(object)
    failed = QtCore.pyqtSignal(str)

    def __init__(self, transport: BaseTransport, req: P.CaptureRequest, parent=None):
        super().__init__(parent)
        self._transport = transport
        self._req = req
        self._stop = threading.Event()

    def run(self) -> None:            # noqa: D102
        try:
            result = self._transport.capture(self._req, self._stop)
        except TransportError as exc:
            self.failed.emit(str(exc))
        except Exception as exc:      # noqa: BLE001 - never kill the thread silently
            self.failed.emit(f"{type(exc).__name__}: {exc}")
        else:
            self.ok.emit(result)

    def cancel(self) -> None:
        self._stop.set()


# ----------------------------------------------------------------- main window
class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} {APP_VERSION}")
        self.resize(1120, 700)

        self._transport: BaseTransport | None = None
        self._worker: CaptureWorker | None = None
        self._last: CaptureResult | None = None
        self._last_request_hex = "-"
        self._last_response_hex = "-"
        self._settings = QtCore.QSettings("daq", "high_speed_daq")

        self._build_ui()
        self._restore_settings()
        self._refresh_ports()
        self._log("就绪。先连接，再采集。")
        self._update_actions()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        self.tabs = QtWidgets.QTabWidget()
        self.tabs.addTab(self._build_connection_tab(), "连接")
        self.tabs.addTab(self._build_capture_tab(), "采集")
        self.setCentralWidget(self.tabs)

        self._build_menu()
        self._build_dock()

        bar = self.statusBar()
        self.lbl_link = QtWidgets.QLabel("未连接")
        self.lbl_rate = QtWidgets.QLabel("-- MSa/s")
        self.lbl_point = QtWidgets.QLabel("-- 点")
        self.lbl_time = QtWidgets.QLabel("--")
        for w in (self.lbl_link, self.lbl_rate, self.lbl_point, self.lbl_time):
            bar.addPermanentWidget(w)

    def _build_connection_tab(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        outer = QtWidgets.QVBoxLayout(page)
        outer.setContentsMargins(28, 24, 28, 24)
        outer.setSpacing(16)

        self.lbl_conn_state = QtWidgets.QLabel("未连接")
        font = self.lbl_conn_state.font()
        font.setPointSize(20)
        font.setBold(True)
        self.lbl_conn_state.setFont(font)
        outer.addWidget(self.lbl_conn_state)

        box = QtWidgets.QGroupBox("链路")
        form = QtWidgets.QFormLayout(box)
        form.setSpacing(10)

        self.cmb_mode = QtWidgets.QComboBox()
        self.cmb_mode.addItems(["串口 (USB-UART, 115200)", "以太网 (TCP)"])
        self.cmb_mode.currentIndexChanged.connect(self._on_mode_changed)
        form.addRow("传输方式", self.cmb_mode)

        self.stack = QtWidgets.QStackedWidget()
        self.stack.addWidget(self._build_serial_page())
        self.stack.addWidget(self._build_tcp_page())
        form.addRow(self.stack)
        outer.addWidget(box)

        row = QtWidgets.QHBoxLayout()
        self.btn_connect = QtWidgets.QPushButton("连接")
        self.btn_connect.setMinimumHeight(34)
        self.btn_connect.clicked.connect(self._on_connect_clicked)
        row.addWidget(self.btn_connect)
        self.btn_disconnect = QtWidgets.QPushButton("断开")
        self.btn_disconnect.setMinimumHeight(34)
        self.btn_disconnect.clicked.connect(self._on_disconnect_clicked)
        row.addWidget(self.btn_disconnect)
        outer.addLayout(row)

        hint = QtWidgets.QLabel(
            "板卡默认：静态 IP 192.168.1.10 / 端口 5001（见 SDK 侧 main.c）。\n"
            "直连 PC 时把网卡设成 192.168.1.x、掩码 255.255.255.0，并关闭防火墙对该端口的拦截。\n"
            "串口模式保持与原 MATLAB 上位机完全相同的字节协议。"
        )
        hint.setStyleSheet("color:#666;")
        outer.addWidget(hint)
        outer.addStretch(1)
        return page

    def _build_serial_page(self) -> QtWidgets.QWidget:
        w = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        self.cmb_port = QtWidgets.QComboBox()
        self.cmb_port.setEditable(True)
        self.cmb_port.setMinimumWidth(320)
        h.addWidget(self.cmb_port, 1)
        btn = QtWidgets.QPushButton("刷新")
        btn.clicked.connect(self._refresh_ports)
        h.addWidget(btn)
        self.cmb_baud = QtWidgets.QComboBox()
        self.cmb_baud.addItems(["115200", "230400", "460800", "921600"])
        h.addWidget(self.cmb_baud)
        return w

    def _build_tcp_page(self) -> QtWidgets.QWidget:
        w = QtWidgets.QWidget()
        h = QtWidgets.QHBoxLayout(w)
        h.setContentsMargins(0, 0, 0, 0)
        self.edit_host = QtWidgets.QLineEdit("192.168.1.10")
        self.edit_host.setMinimumWidth(200)
        h.addWidget(self.edit_host, 1)
        h.addWidget(QtWidgets.QLabel("端口"))
        self.spin_port = QtWidgets.QSpinBox()
        self.spin_port.setRange(1, 65535)
        self.spin_port.setValue(P.DEFAULT_TCP_PORT)
        h.addWidget(self.spin_port)
        return w

    def _build_capture_tab(self) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        root = QtWidgets.QHBoxLayout(page)
        root.setContentsMargins(10, 10, 10, 10)
        root.setSpacing(10)

        col = QtWidgets.QVBoxLayout()
        col.setSpacing(10)

        # -- parameters ------------------------------------------------------
        params = QtWidgets.QGroupBox("参数")
        pf = QtWidgets.QGridLayout(params)
        pf.setSpacing(8)

        pf.addWidget(QtWidgets.QLabel("采样频率"), 0, 0)
        self.spin_freq = QtWidgets.QDoubleSpinBox()
        self.spin_freq.setRange(5.0, 100.0)
        self.spin_freq.setDecimals(3)
        self.spin_freq.setSingleStep(0.5)
        self.spin_freq.setSuffix(" MHz")
        self.spin_freq.setValue(5.0)
        self.spin_freq.valueChanged.connect(self._on_freq_changed)
        pf.addWidget(self.spin_freq, 0, 1)
        pf.addWidget(QtWidgets.QLabel("5 MHz < f0 < 100 MHz"), 1, 0, 1, 2)

        pf.addWidget(QtWidgets.QLabel("实际频率"), 2, 0)
        self.lbl_actual = QtWidgets.QLabel("--")
        self.lbl_actual.setStyleSheet("font-weight:bold;")
        pf.addWidget(self.lbl_actual, 2, 1)

        pf.addWidget(QtWidgets.QLabel("采样深度"), 3, 0)
        self.spin_depth = QtWidgets.QSpinBox()
        self.spin_depth.setRange(2, 32768)
        self.spin_depth.setSingleStep(2)
        self.spin_depth.setValue(256)
        self.spin_depth.valueChanged.connect(self._on_depth_changed)
        pf.addWidget(self.spin_depth, 3, 1)
        col.addWidget(params)

        # -- trigger ---------------------------------------------------------
        trig = QtWidgets.QGroupBox("触发")
        tv = QtWidgets.QVBoxLayout(trig)
        tv.setSpacing(8)

        self.btn_now = QtWidgets.QPushButton("立即采集")
        self.btn_now.clicked.connect(lambda: self._start_capture(P.TRIG_IMM))
        tv.addWidget(self.btn_now)

        self.btn_ext = QtWidgets.QPushButton("等待外部触发 (hardtrigger)")
        self.btn_ext.clicked.connect(lambda: self._start_capture(P.TRIG_EXT))
        tv.addWidget(self.btn_ext)

        line = QtWidgets.QHBoxLayout()
        self.cmb_edge = QtWidgets.QComboBox()
        self.cmb_edge.addItems([">", "<"])
        line.addWidget(self.cmb_edge)
        self.spin_thr = QtWidgets.QDoubleSpinBox()
        self.spin_thr.setRange(-5.0, 5.0)
        self.spin_thr.setDecimals(3)
        self.spin_thr.setSingleStep(0.01)
        self.spin_thr.setValue(0.0)
        self.spin_thr.setSuffix(" V")
        line.addWidget(self.spin_thr, 1)
        self.btn_arm = QtWidgets.QPushButton("Arm")
        self.btn_arm.clicked.connect(self._on_arm)
        line.addWidget(self.btn_arm)
        tv.addLayout(line)
        tv.addWidget(QtWidgets.QLabel("−5 V < U < 5 V（12 bit，1 LSB = 2.44 mV）"))
        col.addWidget(trig)

        self.btn_check = QtWidgets.QPushButton("检查缓冲")
        self.btn_check.clicked.connect(self._on_check_buffer)
        col.addWidget(self.btn_check)

        self.lbl_buffer = QtWidgets.QLabel("缓冲状态：--")
        col.addWidget(self.lbl_buffer)

        col.addStretch(1)
        root.addLayout(col, 0)

        # -- plot ------------------------------------------------------------
        right = QtWidgets.QVBoxLayout()
        self.plot = WaveformView()
        right.addWidget(self.plot, 1)

        btns = QtWidgets.QHBoxLayout()
        self.btn_stop = QtWidgets.QPushButton("停止")
        self.btn_stop.clicked.connect(self._on_stop)
        btns.addWidget(self.btn_stop)

        self.btn_auto = QtWidgets.QPushButton("自动缩放")
        self.btn_auto.clicked.connect(self.plot.autoscale)
        btns.addWidget(self.btn_auto)

        self.btn_export = QtWidgets.QPushButton("导出")
        self.btn_export.clicked.connect(self._on_export)
        btns.addWidget(self.btn_export)

        self.btn_debug = QtWidgets.QPushButton("调试信息")
        self.btn_debug.clicked.connect(self._on_debug)
        btns.addWidget(self.btn_debug)
        btns.addStretch(1)

        self.lbl_summary = QtWidgets.QLabel("--")
        self.lbl_summary.setStyleSheet("color:#444;")
        btns.addWidget(self.lbl_summary)
        right.addLayout(btns)
        root.addLayout(right, 1)
        return page

    def _build_menu(self) -> None:
        m_file = self.menuBar().addMenu("文件")
        act = m_file.addAction("导出数据…")
        act.triggered.connect(self._on_export)
        m_file.addSeparator()
        act = m_file.addAction("退出")
        act.triggered.connect(self.close)

        m_view = self.menuBar().addMenu("视图")
        self.act_log = m_view.addAction("显示日志")
        self.act_log.setCheckable(True)
        self.act_log.setChecked(True)
        self.act_log.toggled.connect(lambda on: self.dock_log.setVisible(on))
        self.act_zero = m_view.addAction("显示 0 V 参考线")
        self.act_zero.setCheckable(True)
        self.act_zero.toggled.connect(self.plot.mark_zero)

        m_help = self.menuBar().addMenu("帮助")
        act = m_help.addAction("协议说明")
        act.triggered.connect(self._on_protocol_help)
        act = m_help.addAction("关于")
        act.triggered.connect(self._on_about)

    def _build_dock(self) -> None:
        self.dock_log = QtWidgets.QDockWidget("日志", self)
        self.txt_log = QtWidgets.QPlainTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setMaximumBlockCount(4000)
        font = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont)
        font.setPointSize(9)
        self.txt_log.setFont(font)
        self.dock_log.setWidget(self.txt_log)
        self.addDockWidget(QtCore.Qt.BottomDockWidgetArea, self.dock_log)

    # ------------------------------------------------------------ settings
    def _restore_settings(self) -> None:
        s = self._settings
        self.cmb_mode.setCurrentIndex(int(s.value("mode", 0)))
        self.cmb_baud.setCurrentText(str(s.value("baud", "115200")))
        self.edit_host.setText(str(s.value("host", "192.168.1.10")))
        self.spin_port.setValue(int(s.value("port", P.DEFAULT_TCP_PORT)))
        self.spin_freq.setValue(float(s.value("freq", 5.0)))
        self.spin_depth.setValue(int(s.value("depth", 256)))
        self.spin_thr.setValue(float(s.value("thr", 0.0)))
        self.cmb_edge.setCurrentText(str(s.value("edge", ">")))
        self._on_mode_changed()

    def _save_settings(self) -> None:
        s = self._settings
        s.setValue("mode", self.cmb_mode.currentIndex())
        s.setValue("baud", self.cmb_baud.currentText())
        s.setValue("host", self.edit_host.text().strip())
        s.setValue("port", self.spin_port.value())
        s.setValue("freq", self.spin_freq.value())
        s.setValue("depth", self.spin_depth.value())
        s.setValue("thr", self.spin_thr.value())
        s.setValue("edge", self.cmb_edge.currentText())

    # -------------------------------------------------------------- helpers
    def _log(self, text: str) -> None:
        stamp = dt.datetime.now().strftime("%H:%M:%S.%f")[:-3]
        self.txt_log.appendPlainText(f"[{stamp}] {text}")

    def _refresh_ports(self) -> None:
        current = self.cmb_port.currentText()
        self.cmb_port.clear()
        try:
            from serial.tools import list_ports
            names = [p.device for p in list_ports.comports()]
        except Exception:                    # noqa: BLE001
            names = []
        if not names:
            names = ["COM1"]
        self.cmb_port.addItems(names)
        if current:
            idx = self.cmb_port.findText(current)
            if idx >= 0:
                self.cmb_port.setCurrentIndex(idx)
            else:
                self.cmb_port.setEditText(current)

    def _on_mode_changed(self) -> None:
        self.stack.setCurrentIndex(self.cmb_mode.currentIndex())
        serial_mode = self.cmb_mode.currentIndex() == 0
        self.btn_check.setEnabled(serial_mode or self._transport is not None)

    def _on_freq_changed(self) -> None:
        actual, divider = P.derive_frequency(self.spin_freq.value())
        self.lbl_actual.setText(f"{actual:.4f} MHz  (÷{divider:.3f})")

    def _on_depth_changed(self) -> None:
        v = self.spin_depth.value()
        if v % 2:
            self.spin_depth.blockSignals(True)
            self.spin_depth.setValue(v - 1 if v > 2 else 2)
            self.spin_depth.blockSignals(False)

    def _update_actions(self) -> None:
        connected = self._transport is not None and self._transport.is_open
        busy = self._worker is not None
        for w in (self.btn_now, self.btn_ext, self.btn_arm, self.btn_check, self.btn_export):
            w.setEnabled(connected and not busy)
        self.btn_stop.setEnabled(busy)
        self.btn_connect.setEnabled(not connected and not busy)
        self.btn_disconnect.setEnabled(connected and not busy)
        self.cmb_mode.setEnabled(not connected)

    def _make_request(self, trigger: int) -> P.CaptureRequest:
        actual, _div = P.derive_frequency(self.spin_freq.value())
        threshold = 0
        if trigger in (P.TRIG_GT, P.TRIG_LT):
            threshold = P.volts_to_counts(self.spin_thr.value())
        req = P.CaptureRequest(
            freq_mhz=max(1, min(255, int(round(actual)))),
            n_samples=self.spin_depth.value(),
            trigger=trigger,
            threshold_counts=threshold,
        )
        req.validate()
        return req

    # ------------------------------------------------------------- connect
    def _on_connect_clicked(self) -> None:
        self._save_settings()
        try:
            if self.cmb_mode.currentIndex() == 0:
                port = self.cmb_port.currentText().strip()
                if not port:
                    raise TransportError("请选择或输入串口名")
                transport: BaseTransport = SerialTransport(port, int(self.cmb_baud.currentText()))
                desc = f"串口 {port}"
            else:
                host = self.edit_host.text().strip() or "192.168.1.10"
                transport = TcpTransport(host, self.spin_port.value())
                desc = f"以太网 {host}:{self.spin_port.value()}"
            transport.open()
        except TransportError as exc:
            self._log(f"连接失败：{exc}")
            QtWidgets.QMessageBox.warning(self, "连接失败", str(exc))
            return

        self._transport = transport
        ident = transport.identify()
        self.lbl_conn_state.setText(f"已连接  ·  {desc}")
        self.lbl_conn_state.setStyleSheet("color:#0A7D28;")
        self.lbl_link.setText(desc)
        self._log(f"已连接 {desc}；板卡标识：{ident}")
        self.tabs.setCurrentIndex(1)
        self._update_actions()

    def _on_disconnect_clicked(self) -> None:
        if self._transport is not None:
            self._log(f"断开 {self.lbl_link.text()}")
            self._transport.close()
        self._transport = None
        self.lbl_conn_state.setText("未连接")
        self.lbl_conn_state.setStyleSheet("")
        self.lbl_link.setText("未连接")
        self._update_actions()

    # ------------------------------------------------------------- capture
    def _on_arm(self) -> None:
        mode = P.TRIG_GT if self.cmb_edge.currentText() == ">" else P.TRIG_LT
        self._start_capture(mode)

    def _start_capture(self, trigger: int) -> None:
        if self._transport is None or not self._transport.is_open:
            QtWidgets.QMessageBox.information(self, "未连接", "请先在“连接”页建立链路。")
            return
        if self._worker is not None:
            return
        try:
            req = self._make_request(trigger)
        except P.ProtocolError as exc:
            QtWidgets.QMessageBox.warning(self, "参数非法", str(exc))
            return

        name = dict((v, k) for k, v in P.TRIGGER_LABELS).get(trigger, str(trigger))
        self._log(
            f"采集：{name}  f={req.freq_mhz} MSa/s  深度={req.n_samples}  "
            f"阈值={req.threshold_counts} counts"
        )
        if isinstance(self._transport, TcpTransport):
            self._last_request_hex = P.encode_request(req).hex(" ")
        else:
            self._last_request_hex = (
                P.serial_set_params(req.freq_mhz, req.n_samples) + P.serial_trigger(trigger, req.threshold_counts)
            ).hex(" ")
        self._log(f"TX {self._last_request_hex}")

        self._worker = CaptureWorker(self._transport, req, self)
        self._worker.ok.connect(self._on_capture_ok)
        self._worker.failed.connect(self._on_capture_failed)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()
        self.lbl_summary.setText("采集中…")
        self._update_actions()

    def _on_stop(self) -> None:
        if self._worker is not None:
            self._log("请求停止…")
            self._worker.cancel()

    def _on_worker_finished(self) -> None:
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.deleteLater()
        self._update_actions()

    def _on_capture_ok(self, result: CaptureResult) -> None:
        self._last = result
        n = len(result.counts)
        volts = result.volts
        t_ns = result.time_ns
        self.plot.set_data(t_ns, volts, "Time (ns)", "Voltage (V)",
                           f"{n} samples @ {result.fs_mhz:.4f} MSa/s")
        rate = n / result.elapsed_s / 1e6 if result.elapsed_s > 0 else 0.0
        self.lbl_rate.setText(f"{result.fs_mhz:.3f} MSa/s")
        self.lbl_point.setText(f"{n} 点")
        self.lbl_time.setText(f"{result.elapsed_s * 1e3:.1f} ms")
        self.lbl_summary.setText(
            f"{n} 点 · {volts.min():+.3f}…{volts.max():+.3f} V · "
            f"μ={volts.mean():+.3f} V · {rate:.2f} MSa/s"
        )
        self._log(
            f"OK {n} 点，{result.elapsed_s * 1e3:.1f} ms，"
            f"均值 {volts.mean():+.4f} V，峰峰 {volts.max() - volts.min():.4f} V，"
            f"链路吞吐 {rate:.2f} MSa/s"
        )

    def _on_capture_failed(self, message: str) -> None:
        self.lbl_summary.setText("采集失败")
        self._log(f"失败：{message}")
        QtWidgets.QMessageBox.warning(self, "采集失败", message)

    # --------------------------------------------------------------- misc
    def _on_check_buffer(self) -> None:
        if self._transport is None or not self._transport.is_open:
            self.lbl_buffer.setText("缓冲状态：未连接")
            return
        words = self._transport.buffer_words()
        if words < 0:
            self.lbl_buffer.setText("缓冲状态：未知")
            self._log("缓冲查询：该链路不支持或查询超时")
        else:
            self.lbl_buffer.setText(f"缓冲状态：{words} 个 32 位字（{words * 2} 采样）")
            self._log(f"缓冲查询：{words} words")

    def _on_export(self) -> None:
        if self._last is None:
            QtWidgets.QMessageBox.information(self, "无数据", "先采集一帧再导出。")
            return
        stamp = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
        default = os.path.join(os.path.expanduser("~"), f"daq_capture_{stamp}.csv")
        path, flt = QtWidgets.QFileDialog.getSaveFileName(
            self, "导出", default,
            "CSV (*.csv);;NumPy 数组 (*.npz);;PNG 图 (*.png);;所有文件 (*)",
        )
        if not path:
            return
        try:
            self._write_export(path, flt)
        except Exception as exc:                       # noqa: BLE001
            QtWidgets.QMessageBox.critical(self, "导出失败", f"{type(exc).__name__}: {exc}")
            self._log(f"导出失败：{exc}")
            return
        self._log(f"已导出 {path}")
        QtWidgets.QMessageBox.information(self, "导出完成", path)

    def _write_export(self, path: str, selected_filter: str) -> None:
        res = self._last
        assert res is not None
        lower = path.lower()
        if lower.endswith(".png") or "PNG" in selected_filter:
            if not lower.endswith(".png"):
                path += ".png"
            self.plot.savefig(path)
            return
        if lower.endswith(".npz"):
            np.savez(
                path,
                counts=res.counts,
                volts=res.volts,
                time_ns=res.time_ns,
                fs_mhz=np.float64(res.fs_mhz),
                transport=res.transport,
            )
            return
        if not lower.endswith(".csv"):
            path += ".csv"
        header = (
            f"# high speed DAQ capture {dt.datetime.now().isoformat(timespec='seconds')}\n"
            f"# transport={res.transport} fs_mhz={res.fs_mhz:.6f} samples={len(res.counts)}\n"
            "time_ns,voltage_v,counts"
        )
        data = np.column_stack([res.time_ns, res.volts, res.counts.astype(np.float64)])
        np.savetxt(path, data, delimiter=",", header=header, comments="", fmt=["%.6f", "%.6f", "%d"])

    def _on_debug(self) -> None:
        res = self._last
        info = [
            f"版本：{APP_NAME} {APP_VERSION}",
            f"链路：{self.lbl_link.text()}",
            f"传输类：{type(self._transport).__name__ if self._transport else '-'}",
            f"协议版本：{P.PROTO_VERSION}",
            f"请求帧（{P.REQ_SIZE} B）：{self._last_request_hex}",
            f"响应头（{P.RSP_SIZE} B）：{self._last_response_hex}",
        ]
        if res is not None:
            info += [
                f"帧长：{len(res.counts)} 采样",
                f"采样率：{res.fs_mhz:.6f} MSa/s",
                f"耗时：{res.elapsed_s * 1e3:.2f} ms",
                f"counts min/max：{res.counts.min()} / {res.counts.max()}",
                f"volts min/max：{res.volts.min():+.4f} / {res.volts.max():+.4f} V",
                f"前 8 点 counts：{res.counts[:8].tolist()}",
            ]
        else:
            info.append("尚无采集数据")
        text = "\n".join(info)
        dlg = QtWidgets.QDialog(self)
        dlg.setWindowTitle("调试信息")
        dlg.resize(720, 360)
        lay = QtWidgets.QVBoxLayout(dlg)
        view = QtWidgets.QPlainTextEdit(text)
        view.setReadOnly(True)
        font = QtGui.QFontDatabase.systemFont(QtGui.QFontDatabase.FixedFont)
        view.setFont(font)
        lay.addWidget(view)
        row = QtWidgets.QHBoxLayout()
        row.addStretch(1)
        btn_copy = QtWidgets.QPushButton("复制")
        btn_copy.clicked.connect(lambda: QtWidgets.QApplication.clipboard().setText(text))
        row.addWidget(btn_copy)
        btn_close = QtWidgets.QPushButton("关闭")
        btn_close.clicked.connect(dlg.accept)
        row.addWidget(btn_close)
        lay.addLayout(row)
        dlg.exec_()

    def _on_protocol_help(self) -> None:
        QtWidgets.QMessageBox.information(
            self, "协议",
            "串口（115200 8N1，小端）\n"
            "  TX: u8 fs[MHz] + u16 记录字节数；u8 触发码 + u16 参数\n"
            "  RX: 每 32 bit FIFO 字按 (w>>16,w>>24,w>>0,w>>8) 发送 → 直接 <u2 读\n"
            "  触发码：1=高于阈值 2=低于阈值 3=立即 4=外部\n\n"
            f"以太网（TCP {P.DEFAULT_TCP_PORT}）\n"
            "  请求 16 B: 'DQ' ver cmd fs_Hz(u16) n_samples(u32) trigger(u8) rsvd\n"
            "              threshold(u16) rsvd\n"
            "  响应 16 B: 'DQ' ver status n_samples(u32) fs_kHz(u32) n_bytes(u32)\n"
            "  随后是 n_bytes 个小端 u16 采样；status 见 protocol.STATUS_TEXT",
        )

    def _on_about(self) -> None:
        QtWidgets.QMessageBox.about(
            self, "关于",
            f"<b>{APP_NAME}</b> {APP_VERSION}<br>"
            "Zynq-7020 高速采集框架上位机<br>"
            "MATLAB App Designer 版本的 PyQt5 重写，支持串口与千兆以太网。",
        )

    # ------------------------------------------------------------- events
    def closeEvent(self, event) -> None:            # noqa: N802
        if self._worker is not None:
            self._worker.cancel()
            self._worker.wait(3000)
        if self._transport is not None:
            self._transport.close()
        self._save_settings()
        super().closeEvent(event)
