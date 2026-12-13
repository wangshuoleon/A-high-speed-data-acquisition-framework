"""Waveform canvas.

The default backend is matplotlib (always present with Anaconda).  Setting
DAQ_PLOT_BACKEND=pyqtgraph switches to pyqtgraph when it is installed, which
makes live redraws much cheaper on big records.
"""

from __future__ import annotations

import os

import numpy as np
from PyQt5 import QtWidgets

_BACKEND = os.environ.get("DAQ_PLOT_BACKEND", "matplotlib").strip().lower()


class WaveformView(QtWidgets.QWidget):
    """Thin facade so the window code never touches a plotting backend."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._impl = None
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        if _BACKEND == "pyqtgraph":
            try:
                from ._plot_pg import PyQtGraphView
                self._impl = PyQtGraphView(self)
            except ImportError:
                self._impl = None
        if self._impl is None:
            from ._plot_mpl import MatplotlibView
            self._impl = MatplotlibView(self)
        layout.addWidget(self._impl)

    # -- API used by the main window ----------------------------------------
    def clear(self) -> None:
        self._impl.clear()

    def set_data(self, x, y, xlabel="Time (ns)", ylabel="Voltage (V)", title="") -> None:
        self._impl.set_data(np.asarray(x), np.asarray(y), xlabel, ylabel, title)

    def autoscale(self) -> None:
        self._impl.autoscale()

    def savefig(self, path: str) -> None:
        self._impl.savefig(path)

    def mark_zero(self, visible: bool) -> None:
        self._impl.mark_zero(visible)
